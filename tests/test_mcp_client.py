"""Test remote schemas and MCP lifecycle without any model provider."""

import asyncio
import gc
import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock
from unittest.mock import AsyncMock, patch
from contextlib import asynccontextmanager
from mcp.types import ListToolsResult, Tool, CallToolResult, TextContent

from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.json_schema import json_schema_arguments
from agent_harness.mcp_client import MCPStdioConfig, connect_mcp
from agent_harness.permissions import PermissionDecision
from agent_harness.tool_registry import ToolContext, ToolRegistry
from pydantic import ValidationError


class RemoteSchemaTests(unittest.TestCase):
    def test_nested_refs_and_schema_snapshots_without_coercion(self):
        schema = {"type": "object", "properties": {"value": {"$ref": "#/$defs/count"}},
                  "required": ["value"], "additionalProperties": False,
                  "$defs": {"count": {"type": "integer", "minimum": 1}}}
        arguments = json_schema_arguments(schema)
        self.assertEqual(arguments.model_validate({"value": 2}).model_dump(), {"value": 2})
        for payload in [{"value": True}, {"value": "2"}, {"value": 0}, {"value": 2, "extra": 1}]:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                arguments.model_validate(payload)
        schema.clear()
        exposed = arguments.model_json_schema()
        exposed.clear()
        self.assertEqual(arguments.model_json_schema()["type"], "object")

    def test_remote_refs_never_trigger_network_access(self):
        arguments = json_schema_arguments({"type": "object", "properties": {
            "value": {"$ref": "https://example.invalid/schema"}}})
        with self.assertRaises(ValidationError):
            arguments.model_validate({"value": 2})

    def test_invalid_schema_fails_at_registration(self):
        for schema in [{"type": "array"}, {"type": "object", "properties": {"x": {"type": "nonsense"}}}]:
            with self.subTest(schema=schema), self.assertRaises(ValueError):
                json_schema_arguments(schema)


class MCPLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.root, Event())
        self.config = MCPStdioConfig(
            name="demo", command=sys.executable,
            args=[str(Path(__file__).resolve().parents[1] / "examples/mcp_server.py")],
            timeout_seconds=3.0,
        )

    async def call(self, registry, name="mcp_demo_add", arguments='{"a": 2, "b": 3}', policy=None):
        result = await execute_tool_call_async(
            call_id="call", name=name, arguments_json=arguments,
            context=self.context, tool_registry=registry, permission_policy=policy,
        )
        return json.loads(result["content"])

    async def test_real_stdio_discovery_invocation_and_close(self):
        baseline = set(asyncio.all_tasks())
        async with connect_mcp(self.config) as registry:
            self.assertIn("mcp_demo_add", [t["function"]["name"] for t in registry.api_tools()])
            result = await self.call(registry)
            self.assertTrue(result["success"])
            self.assertEqual(result["result"]["structured_content"], {"result": 5})
            pid = (await self.call(registry, name="mcp_demo_process_id", arguments="{}"))["result"]["structured_content"]["pid"]
        self.assertEqual(set(asyncio.all_tasks()), baseline)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

        self.assertEqual((await self.call(registry))["error"]["code"], "mcp_unavailable")

    async def test_invalid_arguments_and_denial_do_not_reach_server(self):
        async with connect_mcp(self.config) as registry:
            policy = Mock(return_value=PermissionDecision(allowed=False, reason="Denied"))
            self.assertEqual((await self.call(registry, arguments='{"a": "2", "b": 3}', policy=policy))
                             ["error"]["code"], "invalid_arguments")
            policy.assert_not_called()
            self.assertEqual((await self.call(registry, policy=policy))["error"]["code"], "tool_denied")
            self.assertEqual(policy.call_args.args[0].arguments, {"a": 2, "b": 3})

    async def test_collision_does_not_mutate_supplied_registry(self):
        base = ToolRegistry()
        base.register(name="mcp_demo_add", description="Conflict",
                      arguments_model=json_schema_arguments({"type": "object"}))(lambda c, a: {})
        with self.assertRaises(ValueError):
            async with connect_mcp(self.config, base_registry=base):
                self.fail("Colliding tools must fail before yielding")
        self.assertEqual(len(base.api_tools()), 1)

    async def test_remote_error_is_correlated_and_not_transport_retry(self):
        async with connect_mcp(self.config) as registry:
            result = await self.call(registry, name="mcp_demo_fail", arguments="{}")
            self.assertEqual(result["error"]["code"], "mcp_tool_error")

    async def test_recovery_stops_after_real_disconnect_without_reissuing_tool(self):
        from agent_harness.async_agent_loop import run_agent_async
        from agent_harness.config import RunLimits
        from agent_harness.tool_recovery import ToolRecoveryPolicy
        from test_async_runtime import response
        model = Mock(generate=AsyncMock(side_effect=[response(("mcp_demo_disconnect", {})), response()]))
        async with connect_mcp(self.config) as registry:
            result = await run_agent_async(
                user_input="Task", system_prompt="System", model=model, context=self.context,
                tool_registry=registry, limits=RunLimits(), tool_recovery_policy=ToolRecoveryPolicy(),
            )
            self.assertFalse(registry.get("mcp_demo_disconnect").retry_safe)
        self.assertEqual((result.termination_reason, result.model_calls, result.tool_calls),
                         ("tool_recovery_stopped", 1, 1))
        model.generate.assert_awaited_once()

    async def test_signal_cancel_does_not_destroy_shared_connection(self):
        async with connect_mcp(self.config) as registry:
            task = asyncio.create_task(self.call(registry, name="mcp_demo_wait", arguments='{"seconds": 10}'))
            await asyncio.sleep(0.1)
            self.context.cancel_event.set()
            result = await asyncio.wait_for(task, 2)
            self.assertEqual(result["error"]["code"], "cancelled")
            self.context.cancel_event.clear()
            self.assertTrue((await self.call(registry))["success"])

    async def test_timeout_and_disconnect_fail_without_model_api(self):
        config = self.config.model_copy(update={"timeout_seconds": 0.5})
        async with connect_mcp(config) as registry:
            result = await self.call(registry, name="mcp_demo_wait", arguments='{"seconds": 10}')
            self.assertEqual(result["error"]["code"], "mcp_timeout")
            result = await self.call(registry, name="mcp_demo_disconnect", arguments="{}")
            self.assertEqual(result["error"]["code"], "mcp_unavailable")

    async def test_invalid_command_fails_and_leaves_no_owned_tasks(self):
        config = self.config.model_copy(update={"command": str(self.root / "missing")})
        baseline = set(asyncio.all_tasks())
        with self.assertRaises(ValueError):
            async with connect_mcp(config):
                self.fail("Missing command")
        self.assertEqual(set(asyncio.all_tasks()), baseline)

    async def test_external_cancellation_closes_owner_and_reaps_server(self):
        ready = asyncio.Event()
        baseline = set(asyncio.all_tasks())
        async def run():
            async with connect_mcp(self.config):
                ready.set()
                await asyncio.sleep(30)
        task = asyncio.create_task(run())
        await asyncio.wait_for(ready.wait(), 5)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 5)
        self.assertEqual(set(asyncio.all_tasks()), baseline)



class MCPBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.root, Event())
        self.config = MCPStdioConfig(name="demo", command="literal-command", args=["$LITERAL"])
        self.session = Mock(initialize=AsyncMock(), list_tools=AsyncMock(), call_tool=AsyncMock())
        self.closed = asyncio.Event()

        @asynccontextmanager
        async def transport(params, **kwargs):
            self.params = params
            try:
                yield None, None
            finally:
                self.closed.set()

        @asynccontextmanager
        async def client(*args, **kwargs):
            yield self.session

        self.enterContext(patch("agent_harness.mcp_client.stdio_client", transport))
        self.enterContext(patch("agent_harness.mcp_client.ClientSession", client))

    def page(self, name="echo", **kwargs):
        return ListToolsResult(tools=[Tool(name=name, inputSchema={"type": "object"})], **kwargs)

    async def test_pagination_and_literal_command_args(self):
        self.session.list_tools.side_effect = [self.page(nextCursor="next"), self.page(name="other")]
        async with connect_mcp(self.config) as registry:
            self.assertEqual(len(registry.api_tools()), 2)
            self.assertEqual(self.params.args, ["$LITERAL"])
            self.assertEqual(self.params.env, {})
        self.assertTrue(self.closed.is_set())
        self.assertEqual(self.session.list_tools.call_args.kwargs, {"cursor": "next"})

    async def test_duplicate_names_repeated_cursor_and_unsupported_names_close(self):
        for pages in [[self.page(nextCursor="next"), self.page()],
                      [self.page(nextCursor="same"), self.page(name="other", nextCursor="same")],
                      [self.page(name="contains.space")]]:
            with self.subTest(pages=pages):
                self.closed.clear()
                self.session.list_tools.side_effect = pages
                with self.assertRaises(ValueError):
                    async with connect_mcp(self.config):
                        self.fail("Invalid discovery")
                self.assertTrue(self.closed.is_set())

    async def test_cancellation_during_startup_joins_same_owner_scope(self):
        loop = asyncio.get_running_loop()
        errors = []
        prior_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda loop, context: errors.append(context))
        self.addCleanup(loop.set_exception_handler, prior_handler)
        started, release, cancelled = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def initialize():
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                cancelled.set()
                await release.wait()
        self.session.initialize.side_effect = initialize
        self.session.list_tools.return_value = self.page()
        async def run():
            async with connect_mcp(self.config):
                self.fail("Cancelled startup must not yield")
        baseline = set(asyncio.all_tasks())
        task = asyncio.create_task(run())
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        await asyncio.wait_for(cancelled.wait(), 1)
        self.assertFalse(task.done())
        task.cancel()
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        self.assertTrue(self.closed.is_set())
        self.assertEqual(set(asyncio.all_tasks()), baseline)
        gc.collect()
        await asyncio.sleep(0)
        self.assertEqual(errors, [])

    async def test_output_is_bounded_and_invalid_data_is_feedback(self):
        self.session.list_tools.return_value = self.page()
        async with connect_mcp(self.config) as registry:
            self.session.call_tool.return_value = CallToolResult(
                content=[TextContent(type="text", text="x" * 40_000)])
            message = await execute_tool_call_async(
                call_id="call", name="mcp_demo_echo", arguments_json="{}",
                context=self.context, tool_registry=registry,
            )
            payload = json.loads(message["content"])
            self.assertTrue(payload["result"]["truncated"])
            self.assertEqual(len(payload["result"]["text"]), 20_000)
            self.session.call_tool.side_effect = RuntimeError("sensitive SDK response details")
            message = await execute_tool_call_async(
                call_id="call", name="mcp_demo_echo", arguments_json="{}",
                context=self.context, tool_registry=registry,
            )
            self.assertEqual(json.loads(message["content"])["error"]["code"], "mcp_invalid_response")
            self.assertNotIn("sensitive", message["content"])

    async def test_config_is_strict_and_cwd_is_relative_to_config(self):
        from agent_harness.mcp_client import load_mcp_config
        source = self.root / "server.json"
        source.write_text(json.dumps({"name": "demo", "command": "literal", "cwd": "."}))
        self.assertEqual(load_mcp_config(source).cwd, self.root.resolve())
        for payload in [{"name": "demo", "command": "literal", "extra": 1},
                        {"name": "bad/name", "command": "literal"},
                        {"name": "demo", "command": "literal", "timeout_seconds": 0}]:
            source.write_text(json.dumps(payload))
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                load_mcp_config(source)
