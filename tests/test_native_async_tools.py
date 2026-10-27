"""Native async handlers share validation, permission, and feedback contracts."""

import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from unittest.mock import Mock

from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.dispatch import execute_tool_call
from agent_harness.error import ToolExecutionError
from agent_harness.permissions import PermissionDecision
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


class Arguments(ToolArguments):
    value: int


class NativeAsyncToolsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())), Event())
        self.registry = ToolRegistry()
        self.calls = []

        async def handler(context, arguments):
            self.calls.append((get_ident(), arguments.value))
            return {"value": arguments.value}

        self.registry.register(name="native", description="Native", arguments_model=Arguments)(handler)

    def arguments(self, **kwargs):
        return dict(call_id="call", name="native", arguments_json='{"value": 2}',
                    context=self.context, tool_registry=self.registry, **kwargs)

    async def test_native_handler_stays_on_event_loop_and_policy_uses_worker(self):
        policy_threads = []
        def policy(request):
            policy_threads.append(get_ident())
            return PermissionDecision(allowed=True, reason="Allowed")
        message = await execute_tool_call_async(**self.arguments(permission_policy=policy))
        self.assertEqual(json.loads(message["content"]), {"success": True, "result": {"value": 2}})
        self.assertEqual(self.calls, [(get_ident(), 2)])
        self.assertNotEqual(policy_threads, [get_ident()])

    async def test_invalid_arguments_and_denial_prevent_execution(self):
        policy = Mock(return_value=PermissionDecision(allowed=False, reason="No"))
        kwargs = self.arguments(permission_policy=policy)
        kwargs["arguments_json"] = '{"value": "wrong"}'
        result = await execute_tool_call_async(**kwargs)
        self.assertEqual(json.loads(result["content"])["error"]["code"], "invalid_arguments")
        policy.assert_not_called()
        result = await execute_tool_call_async(**self.arguments(permission_policy=policy))
        self.assertEqual(json.loads(result["content"])["error"]["code"], "tool_denied")
        self.assertEqual(self.calls, [])

    async def test_sync_dispatch_rejects_native_without_creating_coroutine(self):
        result = execute_tool_call(**self.arguments())
        self.assertEqual(json.loads(result["content"])["error"]["code"], "async_tool_required")
        self.assertEqual(self.calls, [])

    async def test_cooperative_cancel_waits_for_handler_finally(self):
        started, closed = asyncio.Event(), asyncio.Event()
        async def handler(context, arguments):
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                await asyncio.sleep(0.01)
                closed.set()
        registry = ToolRegistry()
        registry.register(name="native", description="Native", arguments_model=Arguments)(handler)
        kwargs = self.arguments()
        kwargs["tool_registry"] = registry
        task = asyncio.create_task(execute_tool_call_async(**kwargs))
        await asyncio.wait_for(started.wait(), 1)
        self.context.cancel_event.set()
        result = await asyncio.wait_for(task, 1)
        self.assertTrue(closed.is_set())
        self.assertEqual(json.loads(result["content"])["error"]["code"], "cancelled")

    async def test_expected_remote_failure_is_feedback_programming_error_propagates(self):
        for error in [ToolExecutionError("remote_failure", "Safe failure"), RuntimeError("bug")]:
            registry = ToolRegistry()
            async def handler(context, arguments):
                raise error
            registry.register(name="native", description="Native", arguments_model=Arguments)(handler)
            kwargs = self.arguments()
            kwargs["tool_registry"] = registry
            if isinstance(error, RuntimeError):
                with self.assertRaises(RuntimeError):
                    await execute_tool_call_async(**kwargs)
            else:
                result = await execute_tool_call_async(**kwargs)
                self.assertEqual(json.loads(result["content"])["error"]["code"], "remote_failure")
