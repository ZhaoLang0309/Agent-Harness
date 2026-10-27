"""Opt-in recovery reaches both CLI runtimes without live provider calls."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from agent_harness import cli, cli_async
from agent_harness.run_state import AgentRun
from agent_harness.session import save_session
from agent_harness.tool_registry import ToolRegistry
from test_async_runtime import response
from test_tool_recovery import Arguments


class ToolRecoveryCLITests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"written": True})
        self.registry.register(name="write", description="Write", arguments_model=Arguments)(self.handler)
        for module in [cli, cli_async]:
            self.enterContext(patch.object(module, "registry", self.registry))
            self.enterContext(patch.object(module, "discover_tools"))
        self.enterContext(patch.object(cli, "load_dotenv"))

    def run_cli(self, plans, *, mode="sync", extra=(), chat=False):
        model = Mock(close=Mock(), aclose=AsyncMock())
        model.generate = Mock(side_effect=plans) if mode == "sync" else AsyncMock(side_effect=plans)
        factory = patch.object(cli, "DeepSeekModel", return_value=model) if mode == "sync" else patch.object(
            cli_async, "AsyncDeepSeekModel", return_value=model)
        argv = ["chat"] if chat else ["run", "Task"]
        argv += ["--workspace", str(self.root), *(["--async"] if mode == "async" else []), *extra]
        with factory:
            result = cli.main(argv)
        (model.close if mode == "sync" else model.aclose).assert_called_once()
        return result, model

    def test_argument_repair_reaches_both_runtimes_and_trace(self):
        for mode in ["sync", "async"]:
            with self.subTest(mode=mode):
                trace = self.root / f"{mode}.jsonl"
                result, model = self.run_cli(
                    [response(("write", {"value": "bad"})), response(("write", {"value": 2})), response()],
                    mode=mode, extra=["--max-tool-recoveries", "1", "--approval-mode", "allow", "--trace-file", str(trace)],
                )
                self.assertEqual(result, 0)
                self.assertEqual(model.generate.call_count, 3)
                events = [json.loads(line) for line in trace.read_text().splitlines()]
                recovery = [e for e in events if e["kind"] == "tool_recovery"]
                self.assertEqual([(e["action"], e["recoveries_used"]) for e in recovery], [("repair", 1)])
        self.assertEqual(self.handler.call_count, 2)

    def test_denial_and_exhaustion_return_two_in_both_runtimes(self):
        for mode in ["sync", "async"]:
            for args, call in [(["--approval-mode", "deny"], ("write", {"value": 2})),
                               (["--approval-mode", "allow"], ("write", {"value": "bad"}))]:
                with self.subTest(mode=mode, args=args):
                    result, model = self.run_cli([response(call), response()], mode=mode,
                                                extra=["--max-tool-recoveries", "0", *args])
                    self.assertEqual(result, 2)
                    self.assertEqual(model.generate.call_count, 1)
        self.handler.assert_not_called()

    def test_failed_chat_turn_does_not_overwrite_completed_session(self):
        for mode in ["sync", "async"]:
            session = self.root / f"{mode}.json"
            saved = AgentRun(answer="Done", termination_reason="completed", model_calls=1, messages=[
                {"role": "system", "content": cli.SYSTEM_PROMPT},
                {"role": "user", "content": "Earlier"}, {"role": "assistant", "content": "Done"},
            ])
            save_session(path=session, run=saved)
            original = session.read_bytes()
            with self.subTest(mode=mode), patch("builtins.input", side_effect=["Task", "/exit"]):
                result, model = self.run_cli([response(("write", {"value": 2}))], mode=mode, chat=True,
                                            extra=["--max-tool-recoveries", "1", "--approval-mode", "deny",
                                                   "--session-file", str(session)])
                self.assertEqual(result, 0)
                self.assertEqual(session.read_bytes(), original)
        self.handler.assert_not_called()

    def test_flag_is_optional_and_rejects_negative_budget(self):
        self.assertIsNone(cli.parse_args(["run", "Task"]).max_tool_recoveries)
        self.assertEqual(cli.parse_args(["run", "Task", "--max-tool-recoveries", "0"]).max_tool_recoveries, 0)
        with self.assertRaises(SystemExit) as raised:
            cli.parse_args(["run", "Task", "--max-tool-recoveries", "-1"])
        self.assertEqual(raised.exception.code, 2)
