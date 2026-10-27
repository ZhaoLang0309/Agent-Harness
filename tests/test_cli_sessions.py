import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.session import load_session, save_session


def stored_run(prompt=cli.SYSTEM_PROMPT):
    return AgentRun("Earlier answer", "completed", 1, [
        {"role": "system", "content": prompt},
        {"role": "user", "content": "Earlier question"},
        {"role": "assistant", "content": "Earlier answer"},
    ])


class CLISessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "session.json"
        self.argv = ["chat", "--workspace", str(self.directory),
                     "--session-file", str(self.path)]
        self.model = Mock()
        self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(patch.object(cli, "discover_tools"))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def test_session_option_requires_interactive_mode(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            cli.parse_args(["run", "Task", "--session-file", str(self.path)])
        self.assertEqual(raised.exception.code, 2)
        args = cli.parse_args(self.argv)
        self.assertEqual(args.session_file, self.path)

    def test_missing_session_starts_without_loaded_notice_or_new_file(self) -> None:
        with patch("builtins.input", side_effect=["/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        self.assertFalse(self.path.exists())
        self.assertNotIn("Session loaded.", self.stderr.getvalue())
        self.model.generate.assert_not_called()
        self.model.close.assert_called_once()

    def test_save_then_restart_restores_real_loop_history(self) -> None:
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
        with patch("builtins.input", side_effect=["First task", "/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        first = load_session(path=self.path)
        with patch("builtins.input", side_effect=["Follow-up", "/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        self.assertEqual(requests[1], first.messages + [{"role": "user", "content": "Follow-up"}])
        self.assertEqual(load_session(path=self.path).answer, "Answer 2")
        self.assertEqual(self.model.close.call_count, 2)
        self.assertIn("Session loaded.", self.stderr.getvalue())

    def test_unfinished_turn_does_not_overwrite_saved_session(self) -> None:
        save_session(path=self.path, run=stored_run())
        original = self.path.read_bytes()
        for reason in ["max_steps_exceeded", "model_incomplete", "tool_budget_exceeded"]:
            with self.subTest(reason=reason):
                with patch.object(cli, "run_cli_turn", return_value=AgentRun(None, reason, 1, [])) as run:
                    with patch("builtins.input", side_effect=["Task", "/exit"]):
                        self.assertEqual(cli.main(self.argv), 0)
                self.assertEqual(run.call_args.kwargs["previous_run"], stored_run())
                self.assertEqual(self.path.read_bytes(), original)

    def test_reset_deletes_persisted_history_and_restart_is_empty(self) -> None:
        save_session(path=self.path, run=stored_run())
        with patch("builtins.input", side_effect=["/reset", "/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        self.assertFalse(self.path.exists())
        with patch("builtins.input", side_effect=["/exit"]):
            self.assertEqual(cli.main(self.argv), 0)
        self.model.generate.assert_not_called()

    def test_corruption_prompt_mismatch_and_read_errors_fail_before_input(self) -> None:
        for content in ["invalid json", '{"version":2,"run":{}}']:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with patch("builtins.input") as read_input:
                    self.assertEqual(cli.main(self.argv), 1)
                read_input.assert_not_called()
                self.assertIn("Error:", self.stderr.getvalue())
        save_session(path=self.path, run=stored_run("Different prompt"))
        with patch("builtins.input") as read_input:
            self.assertEqual(cli.main(self.argv), 1)
        read_input.assert_not_called()
        for error in [PermissionError("Cannot read session"), KeyboardInterrupt()]:
            with self.subTest(error=type(error).__name__):
                self.model.reset_mock()
                self.stderr.truncate(0)
                self.stderr.seek(0)
                with patch("agent_harness.cli_session.load_session", side_effect=error):
                    with patch("builtins.input") as read_input:
                        self.assertEqual(cli.main(self.argv), 130 if isinstance(error, KeyboardInterrupt) else 1)
                read_input.assert_not_called()
                self.model.close.assert_called_once()
                self.assertIn("Interrupted." if isinstance(error, KeyboardInterrupt) else "Error:",
                              self.stderr.getvalue())
        self.model.generate.assert_not_called()

    def test_save_failure_reports_error_closes_client_and_preserves_file(self) -> None:
        save_session(path=self.path, run=stored_run())
        original = self.path.read_bytes()
        self.model.reset_mock()
        with patch.object(cli, "run_cli_turn", return_value=stored_run()):
            with patch("agent_harness.cli_session.save_session", side_effect=OSError("Save failed")):
                with patch("builtins.input", side_effect=["Task"]):
                    self.assertEqual(cli.main(self.argv), 1)
        self.assertIn("Save failed", self.stderr.getvalue())
        self.model.close.assert_called_once()
        self.assertEqual(self.path.read_bytes(), original)
