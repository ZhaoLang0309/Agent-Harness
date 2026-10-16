import io
import json
import signal
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli
from agent_harness.config import RunLimits
from agent_harness.providers.base import ModelError
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.trace import JsonlTraceWriter


def completion():
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant", "content": "Done",
        }}],
    )


class CLITraceTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.workspace / "trace.jsonl"
        self.model = Mock()
        self.model.generate.return_value = completion()
        self.create_model = self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))
        self.writers = []

        def create_writer(path):
            writer = JsonlTraceWriter(path)
            self.writers.append(writer)
            self.addCleanup(writer.close)
            return writer

        self.enterContext(patch.object(cli, "JsonlTraceWriter", side_effect=create_writer))

    def argv(self, *, chat=False):
        return (["chat"] if chat else ["run", "Observe."]) + [
            "--workspace", str(self.workspace), "--trace-file", str(self.path), "--tools",
        ]

    def test_run_trace_matches_stderr_events_and_closes_writer(self):
        self.assertEqual(cli.main(self.argv()), 0)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        console = [json.loads(line) for line in self.stderr.getvalue().splitlines() if line.startswith("{")]
        self.assertEqual(records, console)
        self.assertEqual([record["kind"] for record in records],
                         ["model_request", "model_response", "run_finished"])
        self.assertEqual(records[-1]["usage"]["missing_calls"], 1)
        self.assertTrue(self.writers[0]._stream.closed)
        self.assertEqual(self.stdout.getvalue(), "Done\n")

    def test_chat_reset_preserves_trace_and_reuses_writer_across_turns(self):
        with patch("builtins.input", side_effect=["First", "/reset", "Second", "/exit"]):
            self.assertEqual(cli.main(self.argv(chat=True)), 0)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(len(records), 6)
        self.assertEqual(len({record["run_id"] for record in records}), 2)
        self.assertEqual(len(self.writers), 1)
        self.assertTrue(self.writers[0]._stream.closed)

    def test_new_cli_invocation_appends_instead_of_overwriting(self):
        self.assertEqual(cli.main(self.argv()), 0)
        before = self.path.read_bytes()
        self.assertEqual(cli.main(self.argv()), 0)
        self.assertTrue(self.path.read_bytes().startswith(before))
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(len(records), 6)
        self.assertNotEqual(records[0]["run_id"], records[3]["run_id"])

    def test_trace_open_failure_prevents_model_creation(self):
        argv = self.argv()
        argv[argv.index("--trace-file") + 1] = str(self.workspace / "missing" / "trace.jsonl")
        self.assertEqual(cli.main(argv), 1)
        self.create_model.assert_not_called()

    def test_resolved_session_conflict_fails_before_modifying_file(self):
        self.path.write_text('{}\n')
        before = self.path.read_bytes()
        alias = self.workspace / "alias.json"
        alias.symlink_to(self.path)
        argv = self.argv(chat=True) + ["--session-file", str(alias)]
        self.assertEqual(cli.main(argv), 1)
        self.assertIn("Trace file and session file must use different paths.", self.stderr.getvalue())
        self.assertEqual(self.path.read_bytes(), before)
        self.create_model.assert_not_called()

    def test_sink_failure_stops_request_and_restores_signal_and_resources(self):
        writer = Mock(side_effect=OSError("Trace storage failed"))
        previous = signal.getsignal(signal.SIGINT)
        with patch.object(cli, "JsonlTraceWriter", return_value=writer):
            self.assertEqual(cli.main(self.argv()), 1)
        self.model.generate.assert_not_called()
        self.model.close.assert_called_once()
        writer.close.assert_called_once()
        self.assertEqual(writer.call_count, 1)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)

    def test_idle_chat_exit_or_interrupt_closes_trace(self):
        for action, expected in [(EOFError, 0), (KeyboardInterrupt, 130)]:
            with self.subTest(action=action), patch("builtins.input", side_effect=action):
                self.assertEqual(cli.main(self.argv(chat=True)), expected)
                self.assertTrue(self.writers[-1]._stream.closed)

    def test_falsey_callable_is_still_an_event_sink(self):
        class Sink(list):
            def __bool__(self):
                return False

            def __call__(self, event):
                self.append(event)

        sink = Sink()
        cli.run_cli_turn(
            user_input="Observe.", model=self.model, context=ToolContext(self.workspace),
            system_prompt="Use tools.", tool_registry=ToolRegistry(), limits=RunLimits(),
            events_sink=sink,
        )
        self.assertEqual([event.kind for event in sink],
                         ["model_request", "model_response", "run_finished"])

    def test_active_cancellation_is_traced_and_closes_resources(self):
        previous = signal.getsignal(signal.SIGINT)

        def generate(**kwargs):
            signal.raise_signal(signal.SIGINT)
            return completion()

        self.model.generate.side_effect = generate
        self.assertEqual(cli.main(self.argv()), 130)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual([record["kind"] for record in records],
                         ["model_request", "model_response", "run_finished"])
        self.assertEqual(records[-1]["termination_reason"], "cancelled")
        self.assertEqual(records[-1]["usage"]["missing_calls"], 1)
        self.assertTrue(self.writers[0]._stream.closed)
        self.model.close.assert_called_once()
        self.assertIs(signal.getsignal(signal.SIGINT), previous)

    def test_model_failure_leaves_request_without_fabricated_finish(self):
        self.model.generate.side_effect = OSError("Provider unavailable")
        self.assertEqual(cli.main(self.argv()), 1)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual([record["kind"] for record in records], ["model_request", "model_failed"])
        self.assertTrue(self.writers[0]._stream.closed)
        self.model.close.assert_called_once()

    def test_classified_failure_matches_stderr_and_restores_resources(self):
        previous = signal.getsignal(signal.SIGINT)
        self.model.generate.side_effect = ModelError(
            "Model request was rate limited.", category="rate_limit", retryable=True, status_code=429,
        )
        self.assertEqual(cli.main(self.argv()), 1)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        console = [json.loads(line) for line in self.stderr.getvalue().splitlines() if line.startswith("{")]
        self.assertEqual(records, console)
        self.assertEqual([record["kind"] for record in records], ["model_request", "model_failed"])
        self.assertEqual(records[-1]["category"], "rate_limit")
        self.assertIs(records[-1]["retryable"], True)
        self.assertEqual(records[-1]["status_code"], 429)
        self.assertIn("Error: Model request was rate limited.", self.stderr.getvalue())
        self.assertEqual(self.stdout.getvalue(), "")
        self.model.generate.assert_called_once()
        self.model.close.assert_called_once()
        self.assertTrue(self.writers[0]._stream.closed)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)

    def test_failed_chat_turn_preserves_completed_session_file(self):
        session = self.workspace / "session.json"
        argv = self.argv(chat=True) + ["--session-file", str(session)]
        with patch("builtins.input", side_effect=["First", "/exit"]):
            self.assertEqual(cli.main(argv), 0)
        before = session.read_bytes()
        self.model.generate.side_effect = ModelError(
            "Model request timed out.", category="timeout", retryable=True,
        )
        self.model.generate.reset_mock()
        with patch("builtins.input", return_value="Second"):
            self.assertEqual(cli.main(argv), 1)
        self.assertEqual(session.read_bytes(), before)
        self.model.generate.assert_called_once()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual([record["kind"] for record in records[-2:]], ["model_request", "model_failed"])
        self.assertIsNone(records[-1]["status_code"])
        self.assertTrue(self.writers[-1]._stream.closed)

    def test_model_construction_failure_still_closes_trace(self):
        self.create_model.side_effect = OSError("Client initialization failed")
        self.assertEqual(cli.main(self.argv()), 1)
        self.assertEqual(self.path.read_bytes(), b"")
        self.assertTrue(self.writers[0]._stream.closed)

    def retry_argv(self, retries=2):
        return self.argv() + ["--max-model-retries", str(retries),
                              "--retry-base-delay", "0", "--retry-max-delay", "0"]

    def test_retry_trace_correlates_attempts_and_success_usage(self):
        self.model.generate.side_effect = [
            ModelError("Timeout", category="timeout", retryable=True), completion(),
        ]
        self.assertEqual(cli.main(self.retry_argv()), 0)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        console = [json.loads(line) for line in self.stderr.getvalue().splitlines() if line.startswith("{")]
        self.assertEqual(records, console)
        self.assertEqual([record["kind"] for record in records], [
            "model_request", "model_failed", "model_retry", "model_request", "model_response", "run_finished",
        ])
        self.assertEqual([(record["step"], record["attempt"]) for record in records[:-1]],
                         [(1, 1), (1, 1), (1, 1), (1, 2), (1, 2)])
        self.assertEqual(records[-1]["model_calls"], 1)
        self.assertEqual(records[-1]["usage"]["missing_calls"], 1)
        self.assertEqual(self.stdout.getvalue(), "Done\n")
        self.assertEqual(self.model.generate.call_count, 2)
        self.model.close.assert_called_once()
        self.assertTrue(self.writers[0]._stream.closed)

    def test_exhausted_retries_exit_one_and_restore_resources(self):
        previous = signal.getsignal(signal.SIGINT)
        self.model.generate.side_effect = [
            ModelError("Timeout", category="timeout", retryable=True),
            ModelError("Last timeout", category="timeout", retryable=True),
        ]
        self.assertEqual(cli.main(self.retry_argv(retries=1)), 1)
        self.assertEqual(self.model.generate.call_count, 2)
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(records[-1]["kind"], "model_failed")
        self.assertEqual(records[-1]["attempt"], 2)
        self.assertIn("Error: Last timeout", self.stderr.getvalue())
        self.assertEqual(self.stdout.getvalue(), "")
        self.model.close.assert_called_once()
        self.assertTrue(self.writers[0]._stream.closed)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)

    def test_invalid_retry_configuration_prevents_model_creation(self):
        cases = [
            ["--max-model-retries", "-1"], ["--max-model-retries", "11"],
            ["--retry-base-delay", "nan"], ["--retry-max-delay", "inf"],
            ["--retry-base-delay", "-1"], ["--retry-max-delay", "-1"],
            ["--retry-base-delay", "2", "--retry-max-delay", "1"],
        ]
        for options in cases:
            with self.subTest(options=options):
                self.assertEqual(cli.main(self.argv() + options), 1)
        self.create_model.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_sigint_during_backoff_cancels_without_next_request(self):
        previous = signal.getsignal(signal.SIGINT)
        self.model.generate.side_effect = ModelError("Timeout", category="timeout", retryable=True)
        def wait(**kwargs):
            signal.raise_signal(signal.SIGINT)
            return not kwargs["cancel_event"].is_set()
        with patch("agent_harness.agent_loop.wait_for_retry", side_effect=wait):
            self.assertEqual(cli.main(self.retry_argv()), 130)
        self.model.generate.assert_called_once()
        records = [json.loads(line) for line in self.path.read_text().splitlines()]
        self.assertEqual(records[-1]["kind"], "run_finished")
        self.assertEqual(records[-1]["termination_reason"], "cancelled")
        self.assertEqual(records[-1]["model_calls"], 0)
        self.assertEqual(records[-1]["usage"]["missing_calls"], 0)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.assertTrue(self.writers[0]._stream.closed)

    def test_second_sigint_during_backoff_interrupts_and_restores_handler(self):
        previous = signal.getsignal(signal.SIGINT)
        self.model.generate.side_effect = ModelError("Timeout", category="timeout", retryable=True)
        def wait(**kwargs):
            signal.raise_signal(signal.SIGINT)
            signal.raise_signal(signal.SIGINT)
            self.fail("Second SIGINT should raise KeyboardInterrupt")
        with patch("agent_harness.agent_loop.wait_for_retry", side_effect=wait):
            self.assertEqual(cli.main(self.retry_argv()), 130)
        self.model.generate.assert_called_once()
        self.model.close.assert_called_once()
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.assertTrue(self.writers[0]._stream.closed)
