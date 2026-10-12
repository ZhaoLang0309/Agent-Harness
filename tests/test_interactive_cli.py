import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.tool_registry import ToolContext, ToolRegistry


class InteractiveArgumentTests(unittest.TestCase):
    def test_accepts_interactive_without_task(self) -> None:
        args = cli.parse_args(["chat", "--max-steps", "2", "--max-tool-calls", "3"])
        self.assertEqual(args.command, "chat")
        self.assertFalse(hasattr(args, "prompt"))
        self.assertEqual((args.max_steps, args.max_tool_calls), (2, 3))

    def test_rejects_missing_task_and_interactive_task_combinations(self) -> None:
        for argv in [[], ["chat", "Task"], ["chat", ""], ["chat", " "]]:
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.parse_args(argv)
                self.assertEqual(raised.exception.code, 2)


class InteractiveLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))
        self.model = Mock()
        self.registry = ToolRegistry()
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def run_interactive(self):
        return cli.run_interactive(
            limits=RunLimits(max_steps=2, max_tool_calls=3),
            model=self.model, context=self.context, system_prompt="Answer clearly.",
            tool_registry=self.registry,
        )

    def test_skips_blanks_and_preserves_latest_completed_run_after_unfinished_turn(self) -> None:
        first = AgentRun("First answer", "completed", 1, [])
        for reason in ["max_steps_exceeded", "model_incomplete", "tool_budget_exceeded"]:
            with self.subTest(reason=reason):
                unfinished = AgentRun(None, reason, 2, [], tool_calls=3)
                third = AgentRun("Third answer", "completed", 1, [])
                with patch("builtins.input", side_effect=[" ", "first", "second", "third", " /exit "]):
                    with patch.object(cli, "run_agent", side_effect=[first, unfinished, third]) as run:
                        self.assertEqual(self.run_interactive(), 0)
                self.assertEqual(run.call_count, 3)
                self.assertIsNone(run.call_args_list[0].kwargs["previous_run"])
                self.assertIs(run.call_args_list[1].kwargs["previous_run"], first)
                self.assertIs(run.call_args_list[2].kwargs["previous_run"], first)
                for call in run.call_args_list:
                    self.assertIs(call.kwargs["tool_registry"], self.registry)
                    self.assertIs(call.kwargs["on_event"], cli.print_event)
                    self.assertEqual(call.kwargs["limits"].max_steps, 2)
                    self.assertEqual(call.kwargs["limits"].max_tool_calls, 3)
                self.assertIn(f"Termination: {reason}; model calls: 2; tool calls: 3", self.stderr.getvalue())
        self.model.close.assert_not_called()

    def test_reset_clears_history_without_sending_command_to_model(self) -> None:
        first = AgentRun("First answer", "completed", 1, [])
        second = AgentRun("Second answer", "completed", 1, [])
        with patch("builtins.input", side_effect=["first", " /reset ", "second", "/exit"]):
            with patch.object(cli, "run_agent", side_effect=[first, second]) as run:
                self.assertEqual(self.run_interactive(), 0)
        self.assertEqual(run.call_count, 2)
        self.assertEqual([call.kwargs["user_input"] for call in run.call_args_list], ["first", "second"])
        self.assertIsNone(run.call_args_list[1].kwargs["previous_run"])
        self.assertIn("Conversation reset.", self.stderr.getvalue())

    def test_input_eof_exits_without_model_calls(self) -> None:
        with patch("builtins.input", side_effect=EOFError), patch.object(cli, "run_agent") as run:
            self.assertEqual(self.run_interactive(), 0)
        run.assert_not_called()

    def test_eof_during_execution_propagates(self) -> None:
        with patch("builtins.input", return_value="Task"):
            with patch.object(cli, "run_agent", side_effect=EOFError("Execution failed")):
                with self.assertRaisesRegex(EOFError, "Execution failed"):
                    self.run_interactive()


class InteractiveMainTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.argv = ["chat", "--workspace", directory]
        self.model = Mock()
        self.factory = self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.discover = self.enterContext(patch.object(cli, "discover_tools"))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def test_exit_and_eof_return_zero_and_close_client_once(self) -> None:
        for action in ["/exit", EOFError()]:
            with self.subTest(action=action):
                self.model.reset_mock()
                self.factory.reset_mock()
                self.discover.reset_mock()
                with patch("builtins.input", side_effect=[action]):
                    self.assertEqual(cli.main(self.argv), 0)
                self.model.close.assert_called_once()
                self.factory.assert_called_once()
                self.discover.assert_called_once()
                self.model.generate.assert_not_called()

    def test_interrupt_and_handled_model_error_close_client(self) -> None:
        for error, expected in [(KeyboardInterrupt(), 130), (ValueError("Invalid response"), 1)]:
            with self.subTest(error=type(error).__name__):
                self.model.reset_mock()
                with patch("builtins.input", return_value="Task"):
                    with patch.object(cli, "run_agent", side_effect=error):
                        self.assertEqual(cli.main(self.argv), expected)
                self.model.close.assert_called_once()

    def test_real_loop_uses_previous_history_and_resets_on_command(self) -> None:
        requests = []

        def generate(messages, *, tools):
            requests.append(deepcopy(messages))
            return ChatCompletion(
                id="offline", object="chat.completion", created=0, model="fake-model",
                choices=[{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": f"Answer {len(requests)}",
                }}],
            )

        self.model.generate.side_effect = generate
        with patch("builtins.input", side_effect=["first", "second", "/reset", "third", "/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        self.assertEqual([message["role"] for message in requests[1]],
                         ["system", "user", "assistant", "user"])
        self.assertEqual(requests[1][2]["content"], "Answer 1")
        self.assertEqual(requests[2], [{"role": "system", "content": cli.SYSTEM_PROMPT},
                                      {"role": "user", "content": "third"}])
        self.factory.assert_called_once()
        self.discover.assert_called_once()
        self.model.close.assert_called_once()
