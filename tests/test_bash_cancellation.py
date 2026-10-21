import signal
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from agent_harness.tools.bash import BashArguments, _stop_process_group, bash
from agent_harness.tool_registry import ToolContext


class BashCancellationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.cancel = Event()
        self.context = ToolContext(Path(directory), cancel_event=self.cancel)
        self.process = Mock(pid=12345, returncode=-signal.SIGTERM)
        self.process.poll.return_value = -signal.SIGTERM
        self.output = Mock(finished=True)
        self.output.stdout.text = "partial output"
        self.output.stderr.text = "diagnostic"
        self.output.stdout.truncated = False
        self.output.stderr.truncated = False
        self.start = self.enterContext(patch(
            "agent_harness.tools.bash.subprocess.Popen", return_value=self.process,
        ))
        self.create_output = self.enterContext(patch(
            "agent_harness.tools.bash.ProcessOutputCollector", return_value=self.output,
        ))
        self.kill = self.enterContext(patch("agent_harness.tools.bash.os.killpg"))

    def test_graceful_cleanup_preserves_output_without_escalation(self) -> None:
        self.output.finished = False
        self.output.drain_once.side_effect = lambda **kwargs: setattr(self.output, "finished", True)
        _stop_process_group(self.process, output=self.output)
        self.kill.assert_called_once_with(12345, signal.SIGTERM)
        self.assertEqual(self.output.stdout.text, "partial output")
        self.process.wait.assert_called_once()

    def test_cleanup_escalates_after_grace_timeout(self) -> None:
        self.output.finished = False
        self.output.drain_once.side_effect = lambda **kwargs: setattr(self.output, "finished", True)
        with patch("agent_harness.tools.bash.time.monotonic", side_effect=[10, 11]):
            _stop_process_group(self.process, output=self.output)
        self.assertEqual([call.args for call in self.kill.call_args_list],
                         [(12345, signal.SIGTERM), (12345, signal.SIGKILL)])
        self.process.wait.assert_called_once()

    def test_missing_process_group_still_collects_output(self) -> None:
        self.kill.side_effect = ProcessLookupError
        _stop_process_group(self.process, output=self.output)
        self.process.wait.assert_called_once()

    def test_cancellation_after_poll_returns_partial_output(self) -> None:
        self.output.finished = False
        self.process.poll.return_value = None
        def drain(**kwargs):
            self.cancel.set()
            self.output.finished = True
            self.process.poll.return_value = -signal.SIGTERM
        self.output.drain_once.side_effect = drain
        result = bash(self.context, BashArguments(command="sleep 30"))
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["stdout"], "partial output")
        self.kill.assert_called_once_with(12345, signal.SIGTERM)
        self.output.close.assert_called_once()

    def test_deadline_cleans_once_then_raises_configured_timeout(self) -> None:
        with patch("agent_harness.tools.bash.time.monotonic", side_effect=[0, 2, 2]):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                bash(self.context, BashArguments(command="sleep 30", timeout_seconds=2))
        self.assertEqual(caught.exception.timeout, 2)
        self.kill.assert_called_once_with(12345, signal.SIGTERM)
        self.output.close.assert_called_once()

    def test_cancellation_wins_over_deadline(self) -> None:
        self.cancel.set()
        with patch("agent_harness.tools.bash.time.monotonic", return_value=0):
            result = bash(self.context, BashArguments(command="sleep 30"))
        self.assertTrue(result["cancelled"])

    def test_keyboard_interrupt_cleans_then_propagates(self) -> None:
        self.output.finished = False
        def drain(**kwargs):
            self.output.finished = True
            raise KeyboardInterrupt
        self.output.drain_once.side_effect = drain
        with self.assertRaises(KeyboardInterrupt):
            bash(self.context, BashArguments(command="sleep 30"))
        self.kill.assert_called_once_with(12345, signal.SIGTERM)
        self.output.close.assert_called_once()

    def test_reader_error_is_not_converted_into_success(self) -> None:
        original = OSError("read failed")
        self.output.finished = False
        def drain(**kwargs):
            self.output.finished = True
            raise original
        self.output.drain_once.side_effect = drain
        with self.assertRaises(OSError) as caught:
            bash(self.context, BashArguments(command="sleep 30"))
        self.assertIs(caught.exception, original)
        self.output.close.assert_called_once()

    def test_broken_reader_cleanup_falls_back_and_preserves_original_error(self) -> None:
        original = OSError("initial read failed")
        self.output.finished = False
        self.output.drain_once.side_effect = [original, OSError("cleanup read failed")]
        with self.assertRaises(OSError) as caught:
            bash(self.context, BashArguments(command="sleep 30"))
        self.assertIs(caught.exception, original)
        self.assertEqual([call.args for call in self.kill.call_args_list],
                         [(12345, signal.SIGTERM), (12345, signal.SIGKILL)])
        self.output.close.assert_called_once()
        self.process.wait.assert_called_once()

    def test_collector_initialization_failure_reaps_and_closes_pipes(self) -> None:
        original = OSError("selector setup failed")
        self.create_output.side_effect = original
        with self.assertRaises(OSError) as caught:
            bash(self.context, BashArguments(command="sleep 30"))
        self.assertIs(caught.exception, original)
        self.kill.assert_called_once_with(12345, signal.SIGKILL)
        self.process.wait.assert_called_once()
        self.process.stdout.close.assert_called_once()
        self.process.stderr.close.assert_called_once()
