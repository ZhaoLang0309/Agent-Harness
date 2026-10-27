import argparse
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.cli import parse_args


class CLIArgumentTests(unittest.TestCase):
    def test_workspace_defaults_to_current_directory(self) -> None:
        with redirect_stderr(io.StringIO()):
            args = parse_args(["run", "Inspect README.md"])
        self.assertEqual(args.workspace, Path.cwd())
        self.assertEqual(args.max_steps, 10)
        self.assertEqual(args.max_tool_calls, 20)

    def test_accepts_explicit_workspace_and_step_limit(self) -> None:
        with redirect_stderr(io.StringIO()):
            args = parse_args([
                "run", "Inspect README.md", "--workspace", "/tmp", "--max-steps", "2", "--max-tool-calls", "3",
            ])
        self.assertEqual(args.workspace, Path("/tmp"))
        self.assertEqual(args.max_steps, 2)
        self.assertEqual(args.max_tool_calls, 3)

    def test_rejects_invalid_step_limits(self) -> None:
        for value in ["0", "-1", "abc", "1.5"]:
            with self.subTest(value=value), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    parse_args(["run", "Inspect README.md", "--max-steps", value])
                self.assertEqual(raised.exception.code, 2)

    def test_rejects_invalid_tool_limits(self) -> None:
        for value in ["0", "-1", "abc", "1.5"]:
            with self.subTest(value=value), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    parse_args(["run", "Inspect README.md", "--max-tool-calls", value])
                self.assertEqual(raised.exception.code, 2)

    def test_rejects_blank_task(self) -> None:
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                parse_args(["run", "  "])
        self.assertEqual(raised.exception.code, 2)


class CLIRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.workspace = Path(directory)
        self.args = argparse.Namespace(
            command="run", prompt="Inspect README.md", system_prompt=cli.SYSTEM_PROMPT,
            workspace=self.workspace, max_steps=2, max_tool_calls=3, tools=None, max_history_turns=None,
            trace_file=None, approval_mode="allow",
            max_model_retries=0, retry_base_delay=0.5, retry_max_delay=8.0,
            max_input_tokens=None, context_compaction="off", keep_recent_completed_turns=1,
            async_mode=False, stream=False, mcp_config=None, instruction_files=[],
            max_tool_recoveries=None,
        )
        self.enterContext(patch.object(cli, "parse_args", return_value=self.args))
        self.load_env = self.enterContext(patch.object(cli, "load_dotenv"))
        self.model = Mock()
        self.create_model = self.enterContext(patch.object(
            cli, "DeepSeekModel", return_value=self.model,
        ))
        self.run_turn = self.enterContext(patch.object(cli, "run_cli_turn"))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def test_prints_answer_and_closes_client(self) -> None:
        self.run_turn.return_value = AgentRun("Done", "completed", 2, [], tool_calls=3)
        self.assertEqual(cli.main([]), 0)
        self.assertEqual(self.stdout.getvalue(), "Done\n")
        self.assertIn("Termination: completed; model calls: 2; tool calls: 3", self.stderr.getvalue())
        self.model.close.assert_called_once()
        self.run_turn.assert_called_once_with(
            limits=RunLimits(max_steps=2, max_tool_calls=3, max_history_turns=None),
            user_input=self.args.prompt, model=self.model,
            context=cli.ToolContext(workspace=self.workspace),
            system_prompt=cli.SYSTEM_PROMPT, tool_registry=cli.registry,
            events_sink=None, approval_mode="allow",
            tool_recovery_policy=None,
        )

    def test_incomplete_run_returns_exit_code_two(self) -> None:
        for reason in ["max_steps_exceeded", "model_incomplete", "tool_budget_exceeded"]:
            with self.subTest(reason=reason):
                self.model.reset_mock()
                self.run_turn.return_value = AgentRun(None, reason, 2, [])
                self.assertEqual(cli.main([]), 2)
                self.model.close.assert_called_once()
        self.assertEqual(self.stdout.getvalue(), "")

    def test_run_error_closes_client(self) -> None:
        self.run_turn.side_effect = ValueError("Invalid model response")
        self.assertEqual(cli.main([]), 1)
        self.assertIn("Error: Invalid model response", self.stderr.getvalue())
        self.model.close.assert_called_once()

    def test_discovery_error_closes_client_without_running_agent(self) -> None:
        with patch.object(cli, "discover_tools", side_effect=ValueError("Invalid tool package")):
            self.assertEqual(cli.main([]), 1)
        self.model.close.assert_called_once()
        self.run_turn.assert_not_called()
        self.assertIn("Invalid tool package", self.stderr.getvalue())

    def test_interrupt_closes_client(self) -> None:
        self.run_turn.side_effect = KeyboardInterrupt
        self.assertEqual(cli.main([]), 130)
        self.assertIn("Interrupted.", self.stderr.getvalue())
        self.model.close.assert_called_once()

    def test_invalid_workspace_does_not_create_client(self) -> None:
        self.args.workspace = self.workspace / "missing"
        self.assertEqual(cli.main([]), 1)
        self.create_model.assert_not_called()
        self.run_turn.assert_not_called()


class CLITraceIntegrationTests(unittest.TestCase):
    def test_real_loop_prints_correlated_events_and_separate_answer(self) -> None:
        tool_response = ChatCompletion(
            id="tool_response", object="chat.completion", created=0, model="fake-model",
            choices=[{
                "index": 0, "finish_reason": "tool_calls",
                "message": {"role": "assistant", "tool_calls": [{
                    "id": "call_001", "type": "function",
                    "function": {"name": "read", "arguments": '{"path":"README.md"}'},
                }]},
            }],
        )
        final_response = ChatCompletion(
            id="final_response", object="chat.completion", created=0, model="fake-model",
            choices=[{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": "# Test Workspace"},
            }],
        )
        model = Mock()
        request_histories = []
        responses = iter([tool_response, final_response])

        def generate(messages, *, tools):
            # Only the second request contains observations.
            if len(request_histories) == 1:
                payload = json.loads(messages[-1]["content"])
                self.assertTrue(payload["success"])
                self.assertIn("# Test Workspace", payload["result"]["content"])
            request_histories.append([message["role"] for message in messages])
            return next(responses)

        model.generate.side_effect = generate
        stdout, stderr = io.StringIO(), io.StringIO()
        with TemporaryDirectory() as directory:
            (Path(directory) / "README.md").write_text("# Test Workspace\n", encoding="utf-8")
            with patch.object(cli, "load_dotenv"), patch.object(cli, "DeepSeekModel", return_value=model):
                with redirect_stdout(stdout), redirect_stderr(stderr):
                    code = cli.main(["run", "Inspect README.md", "--workspace", directory, "--max-steps", "2", "--approval-mode", "allow"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue(), "# Test Workspace\n")
        lines = stderr.getvalue().splitlines()
        events = [json.loads(line) for line in lines[:-1]]
        self.assertEqual([event["kind"] for event in events], [
            "model_request", "model_response", "tool_started", "tool_finished", "model_request", "model_response", "run_finished",
        ])
        self.assertEqual(len({event["run_id"] for event in events}), 1)
        self.assertTrue(events[0]["run_id"])
        self.assertEqual([event["step"] for event in events if event["kind"] == "model_request"], [1, 2])
        tool_events = [event for event in events if event["kind"] in {"tool_started", "tool_finished"}]
        self.assertEqual([event["call_id"] for event in tool_events], ["call_001", "call_001"])
        self.assertEqual(tool_events[1]["name"], "read")
        self.assertTrue(tool_events[1]["success"])
        self.assertEqual(events[-1]["termination_reason"], "completed")
        self.assertEqual(events[-1]["model_calls"], 2)
        self.assertEqual(events[-1]["tool_calls"], 1)
        self.assertEqual(lines[-1], (
            "Termination: completed; model calls: 2; tool calls: 1; "
            "reported tokens: prompt=0, completion=0, total=0; usage coverage: 0/2"
        ))
        self.assertEqual(request_histories, [
            ["system", "user"], ["system", "user", "assistant", "tool"],
        ])
        self.assertEqual(model.generate.call_count, 2)
        model.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
