"""Async recovery keeps cancellation, streaming, and per-run ledgers isolated."""

import asyncio
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from unittest.mock import AsyncMock, Mock

from agent_harness.agent_loop import run_agent
from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.history_validation import validate_request_history
from agent_harness.providers.base import ModelError
from agent_harness.tool_recovery import ToolRecoveryPolicy
from agent_harness.tool_registry import ToolContext, ToolRegistry
from test_async_runtime import response
from test_stream_assembly import chunk, tool
from test_stream_runtime import FakeStreamingModel
from test_tool_recovery import Arguments


class AsyncToolRecoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        self.calls = []
        async def write(context, arguments):
            self.calls.append(arguments.value)
            return {"written": True}
        self.registry.register(name="write", description="Write", arguments_model=Arguments)(write)

    def model(self, plans):
        model = Mock(generate=AsyncMock())
        model.generate.side_effect = plans
        return model

    async def run_turn(self, model, **kwargs):
        return await run_agent_async(
            user_input="Task", system_prompt="System", context=ToolContext(self.root),
            tool_registry=self.registry, model=model, limits=RunLimits(),
            tool_recovery_policy=kwargs.pop("policy", ToolRecoveryPolicy(max_recoveries=1)), **kwargs,
        )

    async def test_native_repair_then_successful_replay_guard_runs_on_event_loop(self):
        threads, events = [], []
        def observe(event):
            threads.append(get_ident())
            events.append(event)
        model = self.model([response(("write", {"value": "bad"})), response(("write", {"value": 2})),
                            response(("write", {"value": 2}))])
        result = await self.run_turn(model, on_event=observe)
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual(self.calls, [2])
        self.assertEqual([e.action for e in events if e.kind == "tool_recovery"], ["repair", "replay_blocked"])
        self.assertEqual(set(threads), {get_ident()})
        validate_request_history(result.messages)

    async def test_retry_safe_native_error_is_an_observation_before_next_request(self):
        attempts = []
        async def safe(context, arguments):
            attempts.append(arguments.value)
            if len(attempts) == 1:
                raise OSError("Temporary read error")
            return {"value": arguments.value}
        self.registry.register(name="safe", description="Safe", arguments_model=Arguments, retry_safe=True)(safe)
        snapshots = []
        plans = iter([response(("safe", {"value": 2})), response(("safe", {"value": 2})), response()])
        async def generate(**kwargs):
            snapshots.append(deepcopy(kwargs["messages"]))
            return next(plans)
        result = await self.run_turn(Mock(generate=AsyncMock(side_effect=generate)))
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(attempts, [2, 2])
        self.assertEqual(json.loads(snapshots[1][-1]["content"])["error"]["code"], "execution_failed")

    async def test_native_uncertain_side_effect_stops_without_retry(self):
        async def uncertain(context, arguments):
            self.calls.append(arguments.value)
            raise OSError("Unknown remote outcome")
        self.registry.register(name="uncertain", description="Write", arguments_model=Arguments)(uncertain)
        model = self.model([response(("uncertain", {"value": 2})), response()])
        result = await self.run_turn(model)
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual(self.calls, [2])
        self.assertEqual(model.generate.await_count, 1)

    async def test_concurrent_runs_share_immutable_policy_but_not_budget_or_ledger(self):
        policy = ToolRecoveryPolicy(max_recoveries=1)
        plans = lambda: [response(("missing", {})), response(("write", {"value": 2})), response()]
        a, b = await asyncio.gather(self.run_turn(self.model(plans()), policy=policy),
                                    self.run_turn(self.model(plans()), policy=policy))
        self.assertEqual([a.termination_reason, b.termination_reason], ["completed", "completed"])
        self.assertEqual(self.calls, [2, 2])

    async def test_cooperative_cancel_joins_native_cleanup_and_pairs_remaining_calls(self):
        signal = Event()
        started, cleaned = asyncio.Event(), asyncio.Event()
        async def waiting(context, arguments):
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                await asyncio.sleep(0.01)
                cleaned.set()
        self.registry.register(name="wait", description="Wait", arguments_model=Arguments)(waiting)
        model = self.model([response(("wait", {"value": 2}), ("write", {"value": 3}))])
        baseline = set(asyncio.all_tasks())
        task = asyncio.create_task(self.run_turn(model, cancel_event=signal))
        await asyncio.wait_for(started.wait(), 1)
        signal.set()
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertTrue(cleaned.is_set())
        self.assertEqual(self.calls, [])
        validate_request_history(result.messages)
        self.assertEqual(set(asyncio.all_tasks()), baseline)

    async def test_external_cancel_still_propagates_after_cleanup_without_finished_event(self):
        started, release, closing = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def waiting(context, arguments):
            started.set()
            try:
                await asyncio.sleep(30)
            finally:
                closing.set()
                await release.wait()
        self.registry.register(name="wait", description="Wait", arguments_model=Arguments)(waiting)
        events = []
        task = asyncio.create_task(self.run_turn(self.model([response(("wait", {"value": 2}))]), on_event=events.append))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        await asyncio.wait_for(closing.wait(), 1)
        task.cancel()
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        self.assertFalse(any(e.kind == "run_finished" for e in events))

    async def test_partial_stream_never_dispatches_or_enters_recovery(self):
        error = ModelError(message="Stream lost", category="connection", retryable=True, status_code=None)
        model = FakeStreamingModel([chunk({"tool_calls": [tool(name="write", arguments='{"value":')]}), error])
        events = []
        with self.assertRaises(ModelError) as raised:
            await self.run_turn(model, stream=True, on_event=events.append)
        self.assertIs(raised.exception, error)
        self.assertEqual((self.calls, model.opened, model.closed), ([], 1, 1))
        self.assertFalse(any(e.kind in {"tool_started", "tool_recovery", "run_finished"} for e in events))

    async def test_incomplete_model_response_never_starts_tool_recovery(self):
        events = []
        result = await self.run_turn(self.model([response(("write", {"value": 2}), finish_reason="length")]),
                                      on_event=events.append)
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertEqual(self.calls, [])
        self.assertFalse(any(e.kind == "tool_recovery" for e in events))

    async def test_sync_async_outcomes_and_recovery_events_match(self):
        registry = ToolRegistry()
        handler = Mock(return_value={"written": True})
        registry.register(name="write", description="Write", arguments_model=Arguments)(handler)
        plans = [response(("missing", {})), response(("write", {"value": 2})),
                 response(("write", {"value": 2}))]
        events_sync, events_async = [], []
        kwargs = dict(user_input="Task", system_prompt="System", context=ToolContext(self.root),
                      tool_registry=registry, limits=RunLimits(), tool_recovery_policy=ToolRecoveryPolicy())
        sync = run_agent(**kwargs, model=Mock(generate=Mock(side_effect=deepcopy(plans))), on_event=events_sync.append)
        async_result = await run_agent_async(**kwargs, model=self.model(deepcopy(plans)), on_event=events_async.append)
        self.assertEqual(sync, async_result)
        normalize = lambda events: [(e.step, e.call_id, e.error_code, e.action, e.recoveries_used)
                                     for e in events if e.kind == "tool_recovery"]
        self.assertEqual(normalize(events_sync), normalize(events_async))
        self.assertEqual(handler.call_count, 2)
