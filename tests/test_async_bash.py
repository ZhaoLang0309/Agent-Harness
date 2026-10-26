"""Verify async cancellation reaps real owned Bash process groups."""

import asyncio
import importlib
import json
import os
import shlex
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Timer
from unittest.mock import AsyncMock, Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.tool_registry import ToolContext, ToolRegistry


@unittest.skipUnless(os.name == "posix", "Process groups require POSIX.")
class AsyncBashTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.cancel = Event()
        self.marker = self.workspace / "processes.json"
        self.module = importlib.import_module("agent_harness.tools.bash")
        self.registry = ToolRegistry()
        self.registry.register(name="bash", description="Bash", arguments_model=self.module.BashArguments)(self.module.bash)
        self.processes, self.watchdogs = [], []
        self.watchdog_fired = Event()
        original_popen = subprocess.Popen

        def start(*args, **kwargs):
            process = original_popen(*args, **kwargs)
            self.processes.append(process)
            def emergency_stop():
                self.watchdog_fired.set()
                self.stop_group(process.pid)
            timer = Timer(5, emergency_stop)
            timer.daemon = True
            self.watchdogs.append(timer)
            timer.start()
            return process

        self.enterContext(patch.object(self.module.subprocess, "Popen", side_effect=start))
        self.addCleanup(self.cleanup_processes)

    @staticmethod
    def stop_group(group_id):
        try:
            os.killpg(group_id, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def cleanup_processes(self):
        for timer in self.watchdogs:
            timer.cancel()
            timer.join()
        for process in self.processes:
            self.stop_group(process.pid)
            process.wait(timeout=2)

    async def run_cancellation(self, *, external):
        script = (
            "import json,os,signal,subprocess,sys,time\n"
            "from pathlib import Path\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
            "def stop(signum,frame):\n"
            "    child.wait(timeout=2)\n"
            "    sys.exit(0)\n"
            "signal.signal(signal.SIGTERM,stop)\n"
            "Path('processes.json').write_text(json.dumps([os.getpid(),child.pid]))\n"
            "time.sleep(30)\n"
        )
        command = f"exec {shlex.quote(sys.executable)} -c {shlex.quote(script)}"
        response = ChatCompletion(
            id="fake", object="chat.completion", created=0, model="fake",
            choices=[{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "tool_calls": [{"id": "bash-one", "type": "function", "function": {
                    "name": "bash", "arguments": json.dumps({"command": command, "timeout_seconds": 10}),
                }}],
            }}],
        )
        model = Mock(generate=AsyncMock(return_value=response))
        events = []
        task = asyncio.create_task(run_agent_async(
            user_input="Task", model=model, context=ToolContext(self.workspace), system_prompt="System",
            tool_registry=self.registry, limits=RunLimits(), cancel_event=self.cancel, on_event=events.append,
        ))
        try:
            async with asyncio.timeout(2):
                while not self.marker.exists():
                    await asyncio.sleep(0.01)
            if external:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertNotIn("run_finished", [event.kind for event in events])
            else:
                self.cancel.set()
                result = await asyncio.wait_for(task, 3)
                self.assertEqual(result.termination_reason, "cancelled")
                feedback = json.loads(result.messages[-1]["content"])
                self.assertTrue(feedback["result"]["cancelled"])
                self.assertEqual(result.tool_calls, 1)
            self.assertTrue(self.cancel.is_set())
            self.assertFalse(self.watchdog_fired.is_set(), "Emergency watchdog was required")
            self.assertIsNotNone(self.processes[0].returncode)
            async with asyncio.timeout(2):
                for pid in json.loads(self.marker.read_text()):
                    while True:
                        try:
                            os.kill(pid, 0)
                        except ProcessLookupError:
                            break
                        await asyncio.sleep(0.01)
            model.generate.assert_awaited_once()
        finally:
            if not task.done():
                self.cancel.set()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_cooperative_cancel_returns_only_after_process_group_cleanup(self):
        await self.run_cancellation(external=False)

    async def test_external_cancel_propagates_only_after_process_group_cleanup(self):
        await self.run_cancellation(external=True)
