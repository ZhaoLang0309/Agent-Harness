import io
import json
import os
import signal
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Timer
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli, cli_permission as approval
from agent_harness.permissions import ToolPermissionRequest
from agent_harness.providers.base import ModelError
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolArguments, ToolRegistry


class Terminal(io.StringIO):
    def isatty(self):
        return True


class ConsolePolicyTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Event()
        self.request = ToolPermissionRequest("call", "record", {"count": 1}, Path("/tmp"), self.cancel)
        self.stdin = Mock()
        self.stdin.isatty.return_value = True
        self.enterContext(patch.object(approval.sys, "stdin", self.stdin))
        self.stderr = self.enterContext(redirect_stderr(Terminal()))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.read = self.enterContext(patch.object(approval, "_read_approval_line", return_value="yes"))

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            approval.ConsolePermissionPolicy(mode="invalid")

    def test_explicit_modes_never_inspect_or_read_terminal(self):
        for mode, allowed, reason in [("allow", True, "Allowed"), ("deny", False, "Denied")]:
            decision = approval.ConsolePermissionPolicy(mode=mode)(self.request)
            self.assertEqual(decision.allowed, allowed)
            self.assertEqual(decision.reason, f"{reason} by CLI approval mode.")
        self.stdin.isatty.assert_not_called()
        self.read.assert_not_called()
        self.assertEqual(self.stderr.getvalue(), "")

    def test_pre_cancel_overrides_all_modes(self):
        self.cancel.set()
        for mode in ["ask", "allow", "deny"]:
            decision = approval.ConsolePermissionPolicy(mode=mode)(self.request)
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.reason, "Tool approval cancelled.")
        self.read.assert_not_called()
        self.stdin.isatty.assert_not_called()

    def test_both_input_and_error_terminal_are_required(self):
        for stdin_tty, stderr_tty in [(False, False), (True, False), (False, True)]:
            with self.subTest(stdin=stdin_tty, stderr=stderr_tty):
                self.stdin.isatty.return_value = stdin_tty
                stream = Terminal() if stderr_tty else io.StringIO()
                with redirect_stderr(stream):
                    decision = approval.ConsolePermissionPolicy(mode="ask")(self.request)
                self.assertEqual(decision.reason, "Tool approval requires an interactive terminal.")
                self.assertFalse(decision.allowed)
                self.assertEqual(stream.getvalue(), "")
        self.read.assert_not_called()

    def test_only_explicit_yes_allows_once(self):
        for answer in ["y", "YES", " YeS \r", "n", "no", "", "true", "yes please"]:
            with self.subTest(answer=answer):
                self.read.reset_mock()
                self.read.return_value = answer
                decision = approval.ConsolePermissionPolicy(mode="ask")(self.request)
                self.assertEqual(decision.allowed, answer.strip().lower() in ("y", "yes"))
                self.assertEqual(decision.reason, "Approved by user." if decision.allowed else "Denied by user.")
                self.read.assert_called_once_with(cancel_event=self.cancel)
        self.assertEqual(self.stdout.getvalue(), "")
        self.assertIn("Allow this tool call? [y/N]: ", self.stderr.getvalue())

    def test_cancellation_after_yes_prevents_approval(self):
        def cancelled(**kwargs):
            self.cancel.set()
            return "yes"
        self.read.side_effect = cancelled
        decision = approval.ConsolePermissionPolicy(mode="ask")(self.request)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "Tool approval cancelled.")

    def test_none_is_cancelled(self):
        self.read.return_value = None
        self.assertEqual(approval.ConsolePermissionPolicy(mode="ask")(self.request).reason,
                         "Tool approval cancelled.")

    def test_io_errors_and_interrupts_propagate(self):
        for error in [OSError("input failed"), KeyboardInterrupt()]:
            self.read.side_effect = error
            with self.assertRaises(type(error)):
                approval.ConsolePermissionPolicy(mode="ask")(self.request)

    def test_prompt_escapes_all_metadata_and_keeps_full_json(self):
        request = ToolPermissionRequest("id\x1b[31m", "tool\nname", {"text": "中文\x00\n" + "x" * 10000},
                                        Path("/tmp/\x1bworkspace"), self.cancel)
        prompt = approval._format_permission_request(request)
        self.assertTrue(prompt.isascii())
        self.assertNotIn("\x1b", prompt)
        payload = json.loads(prompt.removeprefix("Tool approval required:\n").split("\nAllow this tool call?")[0])
        self.assertEqual(payload, {"call_id": request.call_id, "name": request.name,
                                  "workspace": str(request.workspace), "arguments": request.arguments})

    def test_prompt_rejects_nonfinite_json(self):
        request = ToolPermissionRequest("id", "tool", {"value": float("nan")}, Path("/tmp"))
        with self.assertRaises(ValueError):
            approval._format_permission_request(request)


class ApprovalReaderTests(unittest.TestCase):
    def setUp(self):
        self.cancel = Event()
        self.stdin = Mock()
        self.stdin.fileno.return_value = 42
        self.enterContext(patch.object(approval.sys, "stdin", self.stdin))
        self.select = self.enterContext(patch.object(approval.select, "select", return_value=([42], [], [])))
        self.read = self.enterContext(patch.object(approval.os, "read"))

    def test_pre_cancel_does_not_touch_input(self):
        self.cancel.set()
        self.assertIsNone(approval._read_approval_line(cancel_event=self.cancel))
        self.stdin.fileno.assert_not_called()
        self.select.assert_not_called()

    def test_reads_one_byte_until_newline_and_replaces_invalid_utf8(self):
        self.read.side_effect = [b"y", b"\xff", b"\n"]
        self.assertEqual(approval._read_approval_line(cancel_event=self.cancel), "y�")
        self.assertEqual(self.read.call_count, 3)
        for call in self.read.call_args_list:
            self.assertEqual(call.args, (42, 1))

    def test_eof_discards_partial_answer_and_sets_cancellation(self):
        self.read.side_effect = [b"y", b""]
        self.assertIsNone(approval._read_approval_line(cancel_event=self.cancel))
        self.assertTrue(self.cancel.is_set())

    def test_eof_without_event_returns_none(self):
        self.read.return_value = b""
        self.assertIsNone(approval._read_approval_line(cancel_event=None))

    def test_poll_timeout_then_cancel_does_not_read(self):
        def poll(*args):
            if self.select.call_count == 2:
                self.cancel.set()
            return ([], [], [])
        self.select.side_effect = poll
        self.assertIsNone(approval._read_approval_line(cancel_event=self.cancel))
        self.assertEqual(self.select.call_count, 2)
        self.select.assert_called_with([42], [], [], 0.1)
        self.read.assert_not_called()

    def test_cancel_after_readiness_still_skips_read(self):
        def poll(*args):
            self.cancel.set()
            return ([42], [], [])
        self.select.side_effect = poll
        self.assertIsNone(approval._read_approval_line(cancel_event=self.cancel))
        self.read.assert_not_called()

    def test_os_errors_and_interrupts_are_not_swallowed(self):
        for target in [self.select, self.read]:
            for error in [OSError("broken terminal"), KeyboardInterrupt()]:
                with self.subTest(target=target, error=type(error)):
                    target.side_effect = error
                    with self.assertRaises(type(error)):
                        approval._read_approval_line(cancel_event=self.cancel)
                    target.side_effect = None


@unittest.skipUnless(os.name == "posix", "Approval input uses POSIX select and descriptors.")
class RealTerminalReaderTests(unittest.TestCase):
    def test_typeahead_stays_available_for_next_chat_prompt(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        cancel = Event()
        timer = Timer(2, cancel.set)
        self.addCleanup(timer.cancel)
        timer.start()
        os.write(master, b"yes\nNext task\n")
        with patch.object(approval.sys, "stdin", Mock(fileno=lambda: slave)):
            self.assertEqual(approval._read_approval_line(cancel_event=cancel), "yes")
            self.assertEqual(approval._read_approval_line(cancel_event=cancel), "Next task")
        self.assertFalse(cancel.is_set())

    def test_idle_terminal_wait_is_cancellable(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        cancel = Event()
        timer = Timer(0.05, cancel.set)
        self.addCleanup(timer.cancel)
        timer.start()
        with patch.object(approval.sys, "stdin", Mock(fileno=lambda: slave)):
            self.assertIsNone(approval._read_approval_line(cancel_event=cancel))
        self.assertTrue(cancel.is_set())


class RecordArguments(ToolArguments):
    count: int = 1


def tool_response(*ids):
    return ChatCompletion(id="tools", object="chat.completion", created=0, model="fake", choices=[{
        "index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "tool_calls": [
            {"id": call_id, "type": "function", "function": {"name": "record", "arguments": "{}"}}
            for call_id in ids
        ]},
    }])


def final_response():
    return ChatCompletion(id="final", object="chat.completion", created=0, model="fake", choices=[{
        "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Done"},
    }])


class CLIApprovalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record action.", arguments_model=RecordArguments)(self.handler)
        self.model = Mock()
        self.histories = []
        self.responses = iter([tool_response("one"), final_response()])
        def generate(messages, *, tools):
            self.histories.append(deepcopy(messages))
            return next(self.responses)
        self.model.generate.side_effect = generate
        self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(patch.object(cli, "discover_tools"))
        self.enterContext(patch.object(cli, "registry", self.registry))
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(Terminal()))
        self.stdin = Mock()
        self.stdin.isatty.return_value = True
        self.enterContext(patch.object(approval.sys, "stdin", self.stdin))
        self.read = self.enterContext(patch.object(approval, "_read_approval_line", return_value="yes"))
        self.argv = ["run", "Task", "--workspace", str(self.workspace)]

    def test_parser_defaults_and_choices_for_both_commands(self):
        for argv in [["run", "Task"], ["chat"]]:
            self.assertEqual(cli.parse_args(argv).approval_mode, "ask")
            for mode in ["ask", "allow", "deny"]:
                self.assertEqual(cli.parse_args(argv + ["--approval-mode", mode]).approval_mode, mode)
            with self.assertRaises(SystemExit):
                cli.parse_args(argv + ["--approval-mode", "invalid"])

    def test_default_noninteractive_refuses_without_consuming_input(self):
        self.stdin.isatty.return_value = False
        self.assertEqual(cli.main(self.argv), 0)
        self.handler.assert_not_called()
        self.read.assert_not_called()
        self.stdin.readline.assert_not_called()
        observation = json.loads(self.histories[-1][-1]["content"])
        self.assertEqual(observation["error"], {"code": "tool_denied", "message": "Tool approval requires an interactive terminal."})

    def test_approval_runs_with_defaults_and_prompt_stays_out_of_trace(self):
        trace = self.workspace / "trace.jsonl"
        self.assertEqual(cli.main(self.argv + ["--trace-file", str(trace)]), 0)
        self.handler.assert_called_once()
        self.assertEqual(self.handler.call_args.args[1].count, 1)
        self.assertIn('"count": 1', self.stderr.getvalue())
        self.assertEqual(self.stdout.getvalue(), "Done\n")
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual(events[-1]["termination_reason"], "completed")
        self.assertTrue(next(event for event in events if event["kind"] == "tool_finished")["success"])
        self.assertNotIn("Tool approval required", trace.read_text())
        self.model.close.assert_called_once()

    def test_each_call_gets_separate_decision(self):
        self.responses = iter([tool_response("one", "two"), final_response()])
        self.read.side_effect = ["yes", "no"]
        self.assertEqual(cli.main(self.argv), 0)
        self.assertEqual(self.read.call_count, 2)
        self.handler.assert_called_once()
        observations = [json.loads(message["content"]) for message in self.histories[-1] if message["role"] == "tool"]
        self.assertTrue(observations[0]["success"])
        self.assertEqual(observations[1]["error"]["code"], "tool_denied")

    def test_explicit_allow_bypasses_terminal(self):
        self.stdin.isatty.return_value = False
        self.assertEqual(cli.main(self.argv + ["--approval-mode", "allow"]), 0)
        self.handler.assert_called_once()
        self.read.assert_not_called()

    def test_explicit_deny_bypasses_terminal(self):
        self.assertEqual(cli.main(self.argv + ["--approval-mode", "deny"]), 0)
        self.handler.assert_not_called()
        self.read.assert_not_called()

    def test_denied_call_still_consumes_step_and_attempt(self):
        self.assertEqual(cli.main(self.argv + ["--approval-mode", "deny", "--max-steps", "1"]), 2)
        self.handler.assert_not_called()
        self.assertIn("tool calls: 1", self.stderr.getvalue())

    def test_eof_cancels_run_and_restores_signal_handler(self):
        previous = signal.getsignal(signal.SIGINT)
        def eof(*, cancel_event):
            cancel_event.set()
            return None
        self.read.side_effect = eof
        self.assertEqual(cli.main(self.argv), 130)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.handler.assert_not_called()
        self.assertEqual(self.model.generate.call_count, 1)
        self.model.close.assert_called_once()

    def test_first_sigint_during_real_reader_cancels_without_execution(self):
        previous = signal.getsignal(signal.SIGINT)
        def interrupted(*args):
            signal.raise_signal(signal.SIGINT)
            return ([], [], [])
        # Stop the reader mock temporarily to run the polling implementation.
        self.read.side_effect = REAL_READER
        with patch.object(approval.select, "select", side_effect=interrupted):
            self.assertEqual(cli.main(self.argv), 130)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.handler.assert_not_called()
        self.model.close.assert_called_once()

    def test_second_sigint_interrupts_and_closes_resources(self):
        previous = signal.getsignal(signal.SIGINT)
        def interrupted(*args):
            signal.raise_signal(signal.SIGINT)
            signal.raise_signal(signal.SIGINT)
            return ([], [], [])
        self.read.side_effect = REAL_READER
        trace = self.workspace / "trace.jsonl"
        with patch.object(approval.select, "select", side_effect=interrupted):
            self.assertEqual(cli.main(self.argv + ["--trace-file", str(trace)]), 130)
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.assertIn("Interrupted.", self.stderr.getvalue())
        self.handler.assert_not_called()
        self.model.close.assert_called_once()

    def test_input_error_reports_one_and_restores_resources(self):
        previous = signal.getsignal(signal.SIGINT)
        self.read.side_effect = OSError("terminal input failed")
        self.assertEqual(cli.main(self.argv), 1)
        self.assertIn("Error: terminal input failed", self.stderr.getvalue())
        self.assertIs(signal.getsignal(signal.SIGINT), previous)
        self.handler.assert_not_called()
        self.model.close.assert_called_once()

    def test_chat_propagates_mode_and_creates_policy_per_turn(self):
        self.responses = iter([tool_response("one"), final_response(), tool_response("two"), final_response()])
        with patch("builtins.input", side_effect=["First", "Second", "/exit"]):
            with patch.object(cli, "ConsolePermissionPolicy", wraps=approval.ConsolePermissionPolicy) as factory:
                self.assertEqual(cli.main(["chat", "--workspace", str(self.workspace), "--approval-mode", "allow"]), 0)
        self.assertEqual(factory.call_count, 2)
        for call in factory.call_args_list:
            self.assertEqual(call.kwargs, {"mode": "allow"})
        self.assertEqual(self.handler.call_count, 2)
        self.read.assert_not_called()

    def test_eof_in_chat_preserves_completed_session(self):
        path = self.workspace / "session.json"
        previous = AgentRun("Earlier answer", "completed", 1, [
            {"role": "system", "content": cli.SYSTEM_PROMPT},
            {"role": "user", "content": "Earlier task"},
            {"role": "assistant", "content": "Earlier answer"},
        ])
        save_session(path=path, run=previous)
        original = path.read_bytes()
        def eof(*, cancel_event):
            cancel_event.set()
            return None
        self.read.side_effect = eof
        with patch("builtins.input", side_effect=["Cancelled task", EOFError()]):
            self.assertEqual(cli.main(["chat", "--workspace", str(self.workspace),
                                       "--session-file", str(path)]), 0)
        self.assertEqual(path.read_bytes(), original)
        self.handler.assert_not_called()
        self.assertEqual(self.model.generate.call_count, 1)

    def test_cancelled_chat_turn_does_not_leak_token_or_history(self):
        self.responses = iter([final_response(), tool_response("cancelled"), tool_response("accepted"), final_response()])
        tokens = []
        def decide(*, cancel_event):
            tokens.append(cancel_event)
            if len(tokens) == 1:
                cancel_event.set()
                return None
            return "yes"
        self.read.side_effect = decide
        path = self.workspace / "session.json"
        with patch("builtins.input", side_effect=["Earlier task", "Cancelled task", "Follow-up", "/exit"]):
            self.assertEqual(cli.main(["chat", "--workspace", str(self.workspace),
                                       "--session-file", str(path)]), 0)
        self.assertIsNot(tokens[0], tokens[1])
        self.assertFalse(tokens[1].is_set())
        self.assertEqual([message["content"] for message in self.histories[2] if message["role"] == "user"],
                         ["Earlier task", "Follow-up"])
        self.assertEqual(load_session(path=path).termination_reason, "completed")
        self.handler.assert_called_once()

    def test_model_retry_after_tool_does_not_repeat_approval(self):
        responses = iter([tool_response("one"), ModelError("Timeout", category="timeout", retryable=True), final_response()])
        def generate(messages, *, tools):
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response
        self.model.generate.side_effect = generate
        self.assertEqual(cli.main(self.argv + ["--max-model-retries", "1", "--retry-base-delay", "0"]), 0)
        self.assertEqual(self.model.generate.call_count, 3)
        self.handler.assert_called_once()
        self.read.assert_called_once()


REAL_READER = approval._read_approval_line


if __name__ == "__main__":
    unittest.main()
