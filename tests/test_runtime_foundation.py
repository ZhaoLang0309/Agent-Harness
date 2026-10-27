"""Application-facing runtime boundaries and structural isolation."""

import asyncio
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from agent_harness.agent_loop import run_agent
from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from test_async_runtime import response


class RuntimeFoundationTests(unittest.TestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())))

    def test_registry_changes_during_a_request_do_not_change_this_run(self):
        for asynchronous in [False, True]:
            with self.subTest(asynchronous=asynchronous):
                registry = ToolRegistry()
                handler = Mock(return_value={"ok": True})
                registry.register(name="original", description="Original", arguments_model=ToolArguments)(handler)
                plans = iter([response(("late", {})), response()])
                def generate(**kwargs):
                    if len(registry.api_tools()) == 1:
                        registry.register(name="late", description="Late", arguments_model=ToolArguments)(handler)
                    return next(plans)
                kwargs = dict(user_input="Task", system_prompt="System", context=self.context,
                              tool_registry=registry, limits=RunLimits())
                if asynchronous:
                    result = asyncio.run(run_agent_async(**kwargs, model=Mock(generate=AsyncMock(side_effect=generate))))
                else:
                    result = run_agent(**kwargs, model=Mock(generate=generate))
                self.assertEqual(result.termination_reason, "completed")
                self.assertIn('"unknown_tool"', result.messages[-2]["content"])
                handler.assert_not_called()

    def test_registry_snapshot_is_independent_and_preserves_handler_metadata(self):
        registry = ToolRegistry()
        handler = Mock(return_value={})
        registry.register(name="read", description="Read", arguments_model=ToolArguments, retry_safe=True)(handler)
        snapshot = registry.snapshot()
        registry.register(name="write", description="Write", arguments_model=ToolArguments)(handler)
        self.assertEqual([item["function"]["name"] for item in snapshot.api_tools()], ["read"])
        self.assertIs(snapshot.get("read").handler, handler)
        self.assertTrue(snapshot.get("read").retry_safe)

    def test_package_exports_supported_application_entry_points(self):
        import agent_harness as package
        for name in ["run_agent", "run_agent_async", "RunLimits", "AgentRun", "ToolArguments",
                     "ToolContext", "ToolRegistry", "ToolRecoveryPolicy"]:
            self.assertTrue(callable(getattr(package, name)), name)

    def test_invalid_registration_is_rejected_before_export_or_execution(self):
        for name, description, handler in [("", "Description", lambda c, a: {}),
                                            ("valid", " ", lambda c, a: {}),
                                            ("valid", "Description", None)]:
            with self.subTest(name=name, handler=handler), self.assertRaises((ValueError, TypeError)):
                ToolRegistry().register(name=name, description=description,
                                        arguments_model=ToolArguments)(handler)

    def test_async_cli_has_no_reverse_import_of_main_cli(self):
        process = subprocess.run(
            [sys.executable, "-c", "import sys, agent_harness.cli_async; assert 'agent_harness.cli' not in sys.modules"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)

    def test_package_import_does_not_construct_clients_or_load_optional_integrations(self):
        code = """import openai, sys
def forbidden(*args, **kwargs):
    raise AssertionError('Client constructed during import')
openai.OpenAI = openai.AsyncOpenAI = forbidden
import agent_harness
assert 'agent_harness.cli' not in sys.modules
assert 'mcp' not in sys.modules
"""
        process = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 0, process.stderr)

    def test_package_module_help_needs_no_credentials(self):
        process = subprocess.run(
            [sys.executable, "-m", "agent_harness", "--help"],
            env=dict(os.environ, DEEPSEEK_API_KEY=""), capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("run", process.stdout)

    def test_session_save_failure_keeps_previous_completed_history(self):
        from agent_harness.cli_session import ConversationSession
        from agent_harness.run_state import AgentRun
        session = ConversationSession(system_prompt="System", path=self.context.workspace / "session.json")
        previous = AgentRun("Previous", "completed", 1, [])
        following = AgentRun("Following", "completed", 1, [])
        session.previous_run = previous
        with patch("agent_harness.cli_session.save_session", side_effect=OSError("Disk unavailable")):
            with self.assertRaises(OSError):
                session.accept(following)
        self.assertIs(session.previous_run, previous)

    def test_later_runs_can_use_newly_registered_capabilities(self):
        registry = ToolRegistry()
        snapshot = registry.snapshot()
        handler = Mock(return_value={"ok": True})
        registry.register(name="new", description="New", arguments_model=ToolArguments)(handler)
        kwargs = dict(user_input="Task", system_prompt="System", context=self.context, limits=RunLimits())
        for current in [snapshot, registry]:
            model = Mock(generate=Mock(side_effect=[response(("new", {})), response()]))
            run_agent(**kwargs, model=model, tool_registry=current)
        handler.assert_called_once()

    def test_sync_observer_exception_identity_survives_shared_controller(self):
        error = StopIteration("Observer failed")
        def observe(event):
            if event.kind == "model_response":
                raise error
        with self.assertRaises(StopIteration) as raised:
            run_agent(user_input="Task", system_prompt="System", context=self.context,
                      tool_registry=ToolRegistry(), limits=RunLimits(),
                      model=Mock(generate=Mock(return_value=response())), on_event=observe)
        self.assertIs(raised.exception, error)
