import io
import signal
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.config import RunLimits
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry


def final_response():
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant", "content": "Done",
        }}],
    )


def completed_run():
    return AgentRun("Earlier answer", "completed", 1, [
        {"role": "system", "content": cli.SYSTEM_PROMPT},
        {"role": "user", "content": "Earlier task"},
        {"role": "assistant", "content": "Earlier answer"},
    ])


class CLISignalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(workspace=self.directory)
        self.registry = ToolRegistry()
        self.model = Mock()
        self.original_handler = Mock()
        self.enterContext(patch.object(cli.signal, "getsignal", return_value=self.original_handler))
        self.install_handler = self.enterContext(patch.object(cli.signal, "signal"))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(patch.object(cli, "discover_tools"))
        self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def installed_handler(self):
        return self.install_handler.call_args_list[-1].args[1]

    def turn(self):
        return cli.run_cli_turn(
            user_input="Task", model=self.model, context=self.context,
            system_prompt=cli.SYSTEM_PROMPT, tool_registry=self.registry, limits=RunLimits(),
        )

    def assert_handler_restored(self):
        self.install_handler.assert_called_with(signal.SIGINT, self.original_handler)

    def test_normal_completion_restores_previous_handler(self) -> None:
        self.model.generate.return_value = final_response()
        result = self.turn()
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(self.install_handler.call_count, 2)
        self.assert_handler_restored()

    def test_first_interrupt_does_not_set_event_or_print_inside_handler(self) -> None:
        def generate(messages, *, tools):
            handler = self.installed_handler()
            handler(signal.SIGINT, None)
            self.assertNotIn("Cancellation requested.", self.stderr.getvalue())
            return final_response()

        self.model.generate.side_effect = generate
        with patch.object(Event, "set", side_effect=AssertionError("Signal handler acquired a lock")):
            result = self.turn()
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertIsNone(result.answer)
        self.assertEqual((result.model_calls, result.tool_calls), (1, 0))
        self.assertEqual(self.stderr.getvalue().count("Cancellation requested."), 1)
        self.assert_handler_restored()

    def test_second_interrupt_propagates_and_restores_handler(self) -> None:
        def generate(messages, *, tools):
            handler = self.installed_handler()
            handler(signal.SIGINT, None)
            handler(signal.SIGINT, None)

        self.model.generate.side_effect = generate
        with self.assertRaises(KeyboardInterrupt):
            self.turn()
        self.assert_handler_restored()

    def test_runtime_error_restores_handler(self) -> None:
        self.model.generate.side_effect = ValueError("Model error")
        with self.assertRaisesRegex(ValueError, "Model error"):
            self.turn()
        self.assert_handler_restored()

    def test_each_turn_receives_a_fresh_cancellation_signal(self) -> None:
        tokens = []

        def run(**kwargs):
            token = kwargs["cancel_event"]
            tokens.append(token)
            self.assertFalse(token.is_set())
            if len(tokens) == 1:
                self.installed_handler()(signal.SIGINT, None)
                self.assertTrue(token.is_set())
                return AgentRun(None, "cancelled", 0, [])
            return completed_run()

        with patch.object(cli, "run_agent", side_effect=run):
            self.assertEqual(self.turn().termination_reason, "cancelled")
            self.assertEqual(self.turn().termination_reason, "completed")
        self.assertIsNot(tokens[0], tokens[1])
        self.assertTrue(tokens[0].is_set())
        self.assertFalse(tokens[1].is_set())
        self.assert_handler_restored()

    def test_run_cancellation_and_double_interrupt_exit_130_and_close_client(self) -> None:
        for count in [1, 2]:
            with self.subTest(interrupts=count):
                self.model.reset_mock()

                def generate(messages, *, tools):
                    handler = self.installed_handler()
                    for _ in range(count):
                        handler(signal.SIGINT, None)
                    return final_response()

                self.model.generate.side_effect = generate
                self.assertEqual(cli.main(["run", "Task", "--workspace", str(self.directory), "--tools"]), 130)
                self.model.close.assert_called_once()
                self.assert_handler_restored()

    def test_chat_cancellation_preserves_saved_history_and_continues(self) -> None:
        path = self.directory / "session.json"
        previous = completed_run()
        save_session(path=path, run=previous)
        original = path.read_bytes()
        responses = iter([AgentRun(None, "cancelled", 1, []), previous])
        tasks = iter(["Cancelled task", "Follow-up", "/exit"])

        def read_input(prompt):
            task = next(tasks)
            if task == "Follow-up":
                self.assertEqual(path.read_bytes(), original)
            return task

        def run(**kwargs):
            self.assertEqual(kwargs["previous_run"], previous)
            return next(responses)

        with patch.object(cli, "run_cli_turn", side_effect=run) as turn:
            with patch("builtins.input", side_effect=read_input):
                code = cli.main(["chat", "--workspace", str(self.directory), "--session-file", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(turn.call_count, 2)
        self.assertEqual(load_session(path=path), previous)
        self.model.close.assert_called_once()

    def test_idle_chat_interrupt_exits_without_installing_turn_handler(self) -> None:
        with patch("builtins.input", side_effect=KeyboardInterrupt):
            code = cli.main(["chat", "--workspace", str(self.directory)])
        self.assertEqual(code, 130)
        self.install_handler.assert_not_called()
        self.model.close.assert_called_once()


class ActualSignalIntegrationTests(unittest.TestCase):
    def test_actual_sigint_delivery_cancels_fake_model_turn_and_restores_handler(self) -> None:
        original = signal.getsignal(signal.SIGINT)
        model = Mock()

        def generate(messages, *, tools):
            signal.raise_signal(signal.SIGINT)
            return final_response()

        model.generate.side_effect = generate
        try:
            with TemporaryDirectory() as directory:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    result = cli.run_cli_turn(
                        user_input="Task", model=model, context=ToolContext(workspace=Path(directory)),
                        system_prompt=cli.SYSTEM_PROMPT, tool_registry=ToolRegistry(), limits=RunLimits(),
                    )
            self.assertEqual(result.termination_reason, "cancelled")
            self.assertEqual(result.model_calls, 1)
            self.assertEqual(signal.getsignal(signal.SIGINT), original)
        finally:
            signal.signal(signal.SIGINT, original)
