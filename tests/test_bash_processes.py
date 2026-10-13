import json
import os
import shlex
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread, Timer
from unittest.mock import patch

from agent_harness.tool_registry import ToolContext
from agent_harness.tools.bash import BashArguments, bash


@unittest.skipUnless(os.name == "posix", "Process groups require POSIX.")
class BashProcessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.cancel = Event()
        self.context = ToolContext(self.workspace, cancel_event=self.cancel)
        self.marker = self.workspace / "processes.json"
        self.processes = []
        self.watchdogs = []
        self.watchdog_fired = Event()
        original_popen = subprocess.Popen

        def start(*args, **kwargs):
            process = original_popen(*args, **kwargs)
            self.processes.append(process)

            def emergency_stop():
                self.watchdog_fired.set()
                self.stop_group(process.pid)

            watchdog = Timer(8, emergency_stop)
            watchdog.daemon = True
            self.watchdogs.append(watchdog)
            watchdog.start()
            return process

        self.enterContext(patch("agent_harness.tools.bash.subprocess.Popen", side_effect=start))
        self.addCleanup(self.cleanup_processes)

    @staticmethod
    def stop_group(group_id):
        try:
            os.killpg(group_id, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def cleanup_processes(self):
        for watchdog in self.watchdogs:
            watchdog.cancel()
            watchdog.join()
        for process in self.processes:
            if process.returncode is None:
                self.stop_group(process.pid)
            process.communicate(timeout=2)

    def command(self, *, ignore_term=False, exit_leader=False):
        script = self.workspace / "fixture.py"
        script.write_text(
            "import json, os, signal, subprocess, sys, time\n"
            "from pathlib import Path\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            "def terminate(signum, frame):\n"
            "    child.wait(timeout=2)\n"
            "    sys.exit(0)\n"
            + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignore_term
               else "signal.signal(signal.SIGTERM, terminate)\n")
            + "print('ready output', flush=True)\n"
            "print('ready diagnostic', file=sys.stderr, flush=True)\n"
            "Path('processes.json').write_text(json.dumps([os.getpid(), child.pid]))\n"
            + ("sys.exit(0)\n" if exit_leader else "time.sleep(30)\n"),
            encoding="utf-8",
        )
        return f"exec {shlex.quote(sys.executable)} {shlex.quote(str(script))}"

    def cancel_when_ready(self):
        def observe():
            deadline = time.monotonic() + 5
            while not self.marker.exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            self.cancel.set()

        observer = Thread(target=observe, daemon=True)
        observer.start()
        self.addCleanup(observer.join, 6)

    def assert_processes_terminated(self):
        self.assertFalse(self.watchdog_fired.is_set(), "Emergency watchdog was needed.")
        pids = json.loads(self.marker.read_text(encoding="utf-8"))
        deadline = time.monotonic() + 2
        while True:
            remaining = []
            for pid in pids:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    continue
                remaining.append(pid)
            if not remaining:
                break
            if time.monotonic() >= deadline:
                self.fail(f"Fixture processes have not been reaped: {remaining}")
            time.sleep(0.02)
        self.assertIsNotNone(self.processes[0].returncode)

    def test_normal_output_and_nonzero_exit_are_observations(self):
        result = bash(self.context, BashArguments(
            command="printf hello; printf diagnostic >&2; exit 7",
        ))
        self.assertEqual((result["stdout"], result["stderr"], result["exit_code"]),
                         ("hello", "diagnostic", 7))
        self.assertFalse(result["cancelled"])

    def test_cancellation_stops_parent_and_child_and_preserves_output(self):
        command = self.command()
        self.cancel_when_ready()
        started = time.monotonic()
        result = bash(self.context, BashArguments(command=command))
        self.assertTrue(result["cancelled"])
        self.assertIn("ready output", result["stdout"])
        self.assertIn("ready diagnostic", result["stderr"])
        self.assertLess(time.monotonic() - started, 5)
        self.assert_processes_terminated()

    def test_timeout_stops_parent_and_child(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            bash(self.context, BashArguments(command=self.command(), timeout_seconds=1))
        self.assertEqual(caught.exception.timeout, 1)
        self.assert_processes_terminated()

    def test_ignored_sigterm_escalates_to_sigkill(self):
        command = self.command(ignore_term=True)
        self.cancel_when_ready()
        result = bash(self.context, BashArguments(command=command))
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["exit_code"], -signal.SIGKILL)
        self.assert_processes_terminated()

    def test_exited_leader_does_not_leave_child_holding_output_pipes(self):
        command = self.command(exit_leader=True)
        self.cancel_when_ready()
        result = bash(self.context, BashArguments(command=command))
        self.assertTrue(result["cancelled"])
        self.assert_processes_terminated()
