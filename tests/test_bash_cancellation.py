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
        self.process.communicate.return_value = ("partial output", "diagnostic")
        self.start = self.enterContext(patch(
            "agent_harness.tools.bash.subprocess.Popen", return_value=self.process,
        ))
        self.kill = self.enterContext(patch("agent_harness.tools.bash.os.killpg"))

    def test_graceful_cleanup_returns_output_without_escalation(self) -> None:
        self.assertEqual(_stop_process_group(self.process), ("partial output", "diagnostic"))
        self.kill.assert_called_once_with(12345, signal.SIGTERM)

    def test_cleanup_escalates_after_grace_timeout(self) -> None:
        self.process.communicate.side_effect = [
            subprocess.TimeoutExpired("command", 1), ("partial output", "diagnostic"),
        ]
        self.assertEqual(_stop_process_group(self.process), ("partial output", "diagnostic"))
        self.assertEqual([call.args for call in self.kill.call_args_list],
                         [(12345, signal.SIGTERM), (12345, signal.SIGKILL)])

    def test_missing_process_group_still_collects_output(self) -> None:
        self.kill.side_effect = ProcessLookupError
        self.assertEqual(_stop_process_group(self.process), ("partial output", "diagnostic"))

    def test_cancellation_after_poll_returns_partial_output(self) -> None:
        def communicate(**kwargs):
            if kwargs.get("timeout") == 0.1:
                self.cancel.set()
                raise subprocess.TimeoutExpired("command", 0.1)
            return ("partial output", "diagnostic")

        self.process.communicate.side_effect = communicate
        with patch("agent_harness.tools.bash.time.monotonic", return_value=0):
            result = bash(self.context, BashArguments(command="sleep 30"))
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["stdout"], "partial output")
        self.kill.assert_called_once_with(12345, signal.SIGTERM)

    def test_deadline_cleans_once_then_raises_configured_timeout(self) -> None:
        with patch("agent_harness.tools.bash.time.monotonic", side_effect=[0, 2]):
            with self.assertRaises(subprocess.TimeoutExpired) as caught:
                bash(self.context, BashArguments(command="sleep 30", timeout_seconds=2))
        self.assertEqual(caught.exception.timeout, 2)
        self.kill.assert_called_once_with(12345, signal.SIGTERM)

    def test_cancellation_wins_over_deadline(self) -> None:
        self.cancel.set()
        with patch("agent_harness.tools.bash.time.monotonic", return_value=0):
            result = bash(self.context, BashArguments(command="sleep 30"))
        self.assertTrue(result["cancelled"])

    def test_keyboard_interrupt_cleans_then_propagates(self) -> None:
        self.process.communicate.side_effect = [KeyboardInterrupt, ("", "")]
        with self.assertRaises(KeyboardInterrupt):
            bash(self.context, BashArguments(command="sleep 30"))
        self.kill.assert_called_once_with(12345, signal.SIGTERM)
