"""Exercise async command assembly using fake models and real local tools."""

import asyncio
import io
import json
import signal
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from agent_harness import cli
from agent_harness.providers.base import ModelError
from agent_harness.stream_types import ModelTextDelta
from test_async_runtime import response


class AsyncCLITests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.err = self.enterContext(redirect_stderr(io.StringIO()))
        self.model = Mock(generate=AsyncMock(return_value=response()), aclose=AsyncMock())
        self.factory = self.enterContext(patch("agent_harness.cli_async.AsyncDeepSeekModel", return_value=self.model))
        self.enterContext(patch.object(cli, "load_dotenv"))

    def argv(self, *extra):
        return ["run", "Task", "--workspace", str(self.root), "--async", "--approval-mode", "allow", *extra]

    def test_async_complete_prints_answer_once_and_closes_model(self):
        self.assertEqual(cli.main(self.argv("--tools")), 0)
        self.assertEqual(self.out.getvalue(), "Done\n")
        self.model.aclose.assert_awaited_once()

    def test_instruction_loading_happens_before_model_construction(self):
        file = self.root / "RULES.md"
        file.write_text("Use small changes.")
        self.assertEqual(cli.main(self.argv("--instruction-file", "RULES.md", "--tools")), 0)
        messages = self.model.generate.call_args.kwargs["messages"]
        self.assertIn("Use small changes.", messages[0]["content"])
        self.factory.reset_mock()
        self.assertEqual(cli.main(self.argv("--instruction-file", "missing.md")), 1)
        self.factory.assert_not_called()

    def test_mcp_round_trip_uses_same_permission_and_tool_feedback(self):
        config = self.root / "mcp.json"
        config.write_text(json.dumps({"name": "demo", "command": sys.executable, "args": [
            str(Path(__file__).resolve().parents[1] / "examples/mcp_server.py")]}))
        self.model.generate.side_effect = [response(("mcp_demo_add", {"a": 3, "b": 4})), response()]
        self.assertEqual(cli.main(self.argv("--mcp-config", str(config), "--tools", "mcp_demo_add")), 0,
                         self.err.getvalue())
        messages = self.model.generate.call_args.kwargs["messages"]
        result = json.loads(next(m["content"] for m in messages if m["role"] == "tool"))
        self.assertEqual(result["result"]["structured_content"], {"result": 7})
        self.model.aclose.assert_awaited_once()

    def test_invalid_mcp_config_does_not_construct_client(self):
        config = self.root / "mcp.json"
        config.write_text('{"command": "ignored", "unexpected": true}')
        self.assertEqual(cli.main(self.argv("--mcp-config", str(config))), 1)
        self.factory.assert_not_called()

    def test_partial_stream_is_not_printed_twice_or_saved_after_failure(self):
        async def run(**kwargs):
            kwargs["on_text_delta"](ModelTextDelta("run", 1, 1, "Partial"))
            raise ModelError(message="Failed", category="connection", retryable=True, status_code=None)
        with patch("agent_harness.cli_async.run_agent_async", side_effect=run):
            self.assertEqual(cli.main(self.argv("--stream")), 1)
        self.assertEqual(self.out.getvalue(), "Partial\n")
        self.model.aclose.assert_awaited_once()

    def test_stream_success_uses_provisional_display_and_one_summary(self):
        from agent_harness.run_state import AgentRun
        async def run(**kwargs):
            kwargs["on_text_delta"](ModelTextDelta("run", 1, 1, "Done"))
            return AgentRun(answer="Done", termination_reason="completed", model_calls=1, messages=[], tool_calls=0)
        with patch("agent_harness.cli_async.run_agent_async", side_effect=run):
            self.assertEqual(cli.main(self.argv("--stream")), 0)
        self.assertEqual(self.out.getvalue(), "Done\n")
        self.assertEqual(self.err.getvalue().count("Termination:"), 1)

    def test_signal_handler_restored_and_first_sigint_cancels_request(self):
        old = signal.getsignal(signal.SIGINT)
        async def generate(**kwargs):
            signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
            await asyncio.sleep(30)
        self.model.generate.side_effect = generate
        self.assertEqual(cli.main(self.argv()), 130)
        self.assertIs(signal.getsignal(signal.SIGINT), old)
        self.model.aclose.assert_awaited_once()

    def test_second_sigint_propagates_external_cancel_and_closes_model(self):
        old = signal.getsignal(signal.SIGINT)
        cleaned = []
        async def generate(**kwargs):
            handler = signal.getsignal(signal.SIGINT)
            handler(signal.SIGINT, None)
            handler(signal.SIGINT, None)
            try:
                await asyncio.sleep(30)
            finally:
                cleaned.append(True)
        self.model.generate.side_effect = generate
        self.assertEqual(cli.main(self.argv()), 130)
        self.assertEqual(cleaned, [True])
        self.assertIs(signal.getsignal(signal.SIGINT), old)
        self.model.aclose.assert_awaited_once()

    def test_stream_flag_selects_async_and_actual_stream_assembly(self):
        from test_stream_runtime import FakeStreamingModel
        from test_stream_assembly import chunk
        model = FakeStreamingModel([chunk({"content": "你"}), chunk({"content": "好"}, finish="stop")])
        model.aclose = AsyncMock()
        self.factory.return_value = model
        self.assertEqual(cli.main(["run", "Task", "--stream", "--workspace", str(self.root), "--tools"]), 0)
        self.assertEqual(self.out.getvalue(), "你好\n")
        self.assertEqual((model.opened, model.closed), (1, 1))
        model.aclose.assert_awaited_once()

    def test_chat_only_persists_completed_runs_and_reset_works(self):
        session = self.root / "session.json"
        with patch("builtins.input", side_effect=["Task", "/reset", "Task 2", "/exit"]):
            self.assertEqual(cli.main(["chat", "--async", "--workspace", str(self.root),
                                       "--session-file", str(session), "--tools"]), 0)
        self.assertTrue(session.exists())
        self.assertEqual(self.model.generate.await_count, 2)
        users = [m["content"] for m in self.model.generate.call_args.kwargs["messages"] if m["role"] == "user"]
        self.assertEqual(users, ["Task 2"])
