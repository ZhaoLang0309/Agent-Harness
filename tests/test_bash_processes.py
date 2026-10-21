import json
import os
import shlex
import signal
import subprocess
import sys
import time
import tracemalloc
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
            process.wait(timeout=2)
            for stream in [process.stdout, process.stderr]:
                if stream is not None:
                    stream.close()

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

    def python_command(self, code):
        return f"exec {shlex.quote(sys.executable)} -c {shlex.quote(code)}"

    def assert_direct_process_closed(self):
        self.assertFalse(self.watchdog_fired.is_set(), "Emergency watchdog was needed.")
        process = self.processes[-1]
        self.assertIsNotNone(process.returncode)
        self.assertTrue(process.stdout.closed)
        self.assertTrue(process.stderr.closed)

    def test_large_both_streams_complete_with_bounded_parent_memory(self):
        command = self.python_command(
            "import os\n"
            "for _ in range(128):\n"
            "    os.write(1, b'O' * 65536)\n"
            "    os.write(2, b'E' * 65536)\n"
        )
        self.assertFalse(tracemalloc.is_tracing())
        tracemalloc.start()
        try:
            result = bash(self.context, BashArguments(command=command))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"], "O" * 20_000)
        self.assertEqual(result["stderr"], "E" * 20_000)
        self.assertTrue(result["stdout_truncated"])
        self.assertTrue(result["stderr_truncated"])
        self.assertLess(peak, 4 * 1_048_576)
        self.assert_direct_process_closed()

    def test_exact_limit_and_one_extra_character(self):
        for length in [20_000, 20_001]:
            with self.subTest(length=length):
                command = self.python_command(f"import os; os.write(1, b'x' * {length})")
                result = bash(self.context, BashArguments(command=command))
                self.assertEqual(result["stdout"], "x" * 20_000)
                self.assertEqual(result["stdout_truncated"], length > 20_000)
                self.assertEqual(result["stderr"], "")
                self.assertFalse(result["stderr_truncated"])
                self.assert_direct_process_closed()

    def test_eof_flushes_replacement_character_and_final_newline(self):
        command = self.python_command("import os; os.write(1, b'A\\xe4'); os.write(2, b'B\\r')")
        result = bash(self.context, BashArguments(command=command))
        self.assertEqual(result["stdout"], "A�")
        self.assertEqual(result["stderr"], "B\n")
        self.assert_direct_process_closed()

    def test_closed_output_pipes_do_not_finish_a_running_process(self):
        command = self.python_command("import os,time; os.close(1); os.close(2); time.sleep(0.25)")
        started = time.monotonic()
        result = bash(self.context, BashArguments(command=command))
        self.assertGreaterEqual(time.monotonic() - started, 0.2)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"], "")
        self.assert_direct_process_closed()

    def noisy_command(self):
        return self.python_command(
            "import os\n"
            "from pathlib import Path\n"
            "os.write(1, b'O' * 65536)\n"
            "os.write(2, b'E' * 65536)\n"
            "Path('processes.json').write_text('ready')\n"
            "while True:\n"
            "    os.write(1, b'O' * 65536)\n"
            "    os.write(2, b'E' * 65536)\n"
        )

    def test_continuous_output_remains_cancellable_after_truncation(self):
        self.cancel_when_ready()
        started = time.monotonic()
        result = bash(self.context, BashArguments(command=self.noisy_command()))
        self.assertLess(time.monotonic() - started, 5)
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["stdout"], "O" * 20_000)
        self.assertEqual(result["stderr"], "E" * 20_000)
        self.assertTrue(result["stdout_truncated"])
        self.assertTrue(result["stderr_truncated"])
        self.assert_direct_process_closed()

    def test_continuous_output_still_times_out_and_is_reaped(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            bash(self.context, BashArguments(command=self.noisy_command(), timeout_seconds=1))
        self.assertEqual(caught.exception.timeout, 1)
        self.assert_direct_process_closed()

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
