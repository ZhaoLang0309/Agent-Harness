"""Exercise the actual async request/retry/dispatch chain with fake models."""

import asyncio
import json
import unittest
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import AsyncMock, Mock

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.async_agent_loop import run_agent_async
from agent_harness.compaction import CompactionPolicy
from agent_harness.config import RunLimits
from agent_harness.context import ContextEstimate
from agent_harness.permissions import PermissionDecision
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.run_state import AgentRun
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


def response(*calls, usage=None, finish_reason=None):
    message = {"role": "assistant", "content": "Done"}
    if calls:
        message = {"role": "assistant", "tool_calls": [
            {"id": f"call_{index}", "type": "function", "function": {
                "name": name, "arguments": json.dumps(arguments),
            }} for index, (name, arguments) in enumerate(calls)
        ]}
    return ChatCompletion(
        id="fake", object="chat.completion", created=0, model="fake", usage=usage,
        choices=[{"index": 0, "finish_reason": finish_reason or ("tool_calls" if calls else "stop"),
                  "message": message}],
    )


class RecordArguments(ToolArguments):
    value: str = "default"


class AsyncRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.workspace)
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record", arguments_model=RecordArguments)(self.handler)
        self.model = Mock(generate=AsyncMock(return_value=response()))
        self.signal = Event()
        self.events = []

    async def run_turn(self, *, limits=None, observer=None, **kwargs):
        return await run_agent_async(
            user_input="Task", system_prompt="System", context=self.context,
            tool_registry=self.registry, model=self.model,
            limits=limits if limits is not None else RunLimits(),
            cancel_event=self.signal, on_event=observer or self.events.append, **kwargs,
        )

    async def test_pending_request_signal_cancel_joins_cleanup_without_failure_or_usage(self):
        started, cleaned = asyncio.Event(), asyncio.Event()
        async def generate(**kwargs):
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                await asyncio.sleep(0.01)
                cleaned.set()
        self.model.generate.side_effect = generate
        baseline = set(asyncio.all_tasks())
        task = asyncio.create_task(self.run_turn())
        await started.wait()
        self.signal.set()
        result = await asyncio.wait_for(task, 1)
        self.assertTrue(cleaned.is_set())
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual((result.model_calls, result.tool_calls), (0, 0))
        self.assertEqual((result.usage.reported_calls, result.usage.missing_calls), (0, 0))
        self.assertEqual([event.kind for event in self.events], ["model_request", "run_finished"])
        self.assertEqual(set(asyncio.all_tasks()), baseline)
        self.model.close.assert_not_called()

    async def test_pending_request_external_cancel_sets_signal_after_owned_cleanup(self):
        started, cleaned = asyncio.Event(), asyncio.Event()
        async def generate(**kwargs):
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                cleaned.set()
        self.model.generate.side_effect = generate
        task = asyncio.create_task(self.run_turn())
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.signal.is_set())
        self.assertTrue(cleaned.is_set())
        self.assertEqual([event.kind for event in self.events], ["model_request"])

    async def test_retry_recovery_keeps_attempt_events_and_does_not_repeat_tools_or_policy(self):
        self.model.generate.side_effect = [
            response(("record", {})),
            ModelError("timeout", category="timeout", retryable=True), response(),
        ]
        policy = Mock(return_value=PermissionDecision(allowed=True, reason="Allowed"))
        limits = RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=0, max_delay_seconds=0))
        result = await self.run_turn(limits=limits, permission_policy=policy)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual((result.model_calls, result.tool_calls), (2, 1))
        self.assertEqual(result.usage.missing_calls, 2)
        self.handler.assert_called_once()
        policy.assert_called_once()
        self.assertEqual([(event.step, event.attempt) for event in self.events if event.kind == "model_request"],
                         [(1, 1), (2, 1), (2, 2)])
        self.assertEqual([event.kind for event in self.events], [
            "model_request", "model_response", "tool_started", "tool_finished", "model_request",
            "model_failed", "model_retry", "model_request", "model_response", "run_finished",
        ])

    async def test_cooperative_cancel_from_retry_event_prevents_next_attempt(self):
        self.model.generate.side_effect = ModelError("timeout", category="timeout", retryable=True)
        def observe(event):
            self.events.append(event)
            if event.kind == "model_retry":
                self.signal.set()
        limits = RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=10, max_delay_seconds=10))
        result = await asyncio.wait_for(self.run_turn(limits=limits, observer=observe), 1)
        self.assertEqual(result.termination_reason, "cancelled")
        self.model.generate.assert_awaited_once()
        self.assertEqual(result.model_calls, 0)
        self.assertEqual([event.kind for event in self.events],
                         ["model_request", "model_failed", "model_retry", "run_finished"])

    async def test_external_cancel_during_retry_wait_does_not_emit_normal_finish(self):
        retrying = asyncio.Event()
        self.model.generate.side_effect = ModelError("timeout", category="timeout", retryable=True)
        def observe(event):
            self.events.append(event)
            if event.kind == "model_retry":
                retrying.set()
        limits = RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=10, max_delay_seconds=10))
        task = asyncio.create_task(self.run_turn(limits=limits, observer=observe))
        await retrying.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.signal.is_set())
        self.model.generate.assert_awaited_once()
        self.assertNotIn("run_finished", [event.kind for event in self.events])

    async def test_terminal_error_propagates_identity_without_retry(self):
        error = ModelError("denied", category="permission_denied", retryable=False)
        self.model.generate.side_effect = error
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(limits=RunLimits(retry=RetryPolicy(max_retries=2)))
        self.assertIs(caught.exception, error)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])
        self.model.generate.assert_awaited_once()

    async def test_completed_response_wins_race_and_records_usage_before_cancel(self):
        usage = {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}
        async def generate(**kwargs):
            self.signal.set()
            return response(usage=usage)
        self.model.generate.side_effect = generate
        result = await self.run_turn()
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(result.usage.total_tokens, 5)
        self.assertEqual(result.messages[-1]["content"], "Done")
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_response", "run_finished"])

    async def test_terminal_error_wins_race_with_signal_and_remains_an_error(self):
        error = ModelError("denied", category="permission_denied", retryable=False)
        async def generate(**kwargs):
            self.signal.set()
            raise error
        self.model.generate.side_effect = generate
        with self.assertRaises(ModelError) as caught:
            await self.run_turn()
        self.assertIs(caught.exception, error)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])

    async def test_incomplete_response_still_precedes_response_callback_cancel(self):
        self.model.generate.return_value = response(finish_reason="length")
        def observe(event):
            self.events.append(event)
            if event.kind == "model_response":
                self.signal.set()
        result = await self.run_turn(observer=observe)
        self.assertEqual(result.termination_reason, "model_incomplete")

    async def test_shared_model_concurrent_runs_isolate_cancellation_history_and_events(self):
        started_a, started_b, release_b = asyncio.Event(), asyncio.Event(), asyncio.Event()
        cleaned_a = asyncio.Event()
        signal_b = Event()
        async def generate(messages, **kwargs):
            if messages[-1]["content"] == "A":
                started_a.set()
                try:
                    await asyncio.sleep(10)
                finally:
                    cleaned_a.set()
            started_b.set()
            await release_b.wait()
            return response()
        self.model.generate.side_effect = generate
        events_a, events_b = [], []
        def start(text, signal, events):
            return asyncio.create_task(run_agent_async(
                user_input=text, model=self.model, context=self.context, system_prompt="System",
                tool_registry=self.registry, limits=RunLimits(), cancel_event=signal, on_event=events.append,
            ))
        task_a, task_b = start("A", self.signal, events_a), start("B", signal_b, events_b)
        try:
            await asyncio.gather(started_a.wait(), started_b.wait())
            self.signal.set()
            result_a = await asyncio.wait_for(task_a, 1)
            self.assertTrue(cleaned_a.is_set())
            self.assertFalse(task_b.done())
            self.assertFalse(signal_b.is_set())
        finally:
            release_b.set()
            await asyncio.gather(task_a, task_b, return_exceptions=True)
        result_b = task_b.result()
        self.assertEqual((result_a.termination_reason, result_b.termination_reason), ("cancelled", "completed"))
        self.assertEqual((result_a.messages[1]["content"], result_b.messages[1]["content"]), ("A", "B"))
        self.assertNotEqual(events_a[0].run_id, events_b[0].run_id)
        self.assertEqual((result_a.model_calls, result_b.model_calls), (0, 1))
        self.assertIsNone(self.context.cancel_event)
        self.model.close.assert_not_called()

    async def test_sync_async_tool_roundtrip_matches_results_and_normalized_events(self):
        responses = [response(("record", {})), response()]
        sync_model = Mock(generate=Mock(side_effect=deepcopy(responses)))
        self.model.generate.side_effect = deepcopy(responses)
        sync_events = []
        sync_result = run_agent(
            user_input="Task", system_prompt="System", model=sync_model, context=self.context,
            tool_registry=self.registry, limits=RunLimits(), on_event=sync_events.append,
        )
        async_result = await self.run_turn()
        self.assertEqual(async_result, sync_result)
        def normalized(events):
            return [{key: value for key, value in asdict(event).items() if key not in {"run_id", "elapsed_seconds"}}
                    for event in events]
        self.assertEqual(normalized(sync_events), normalized(self.events))

    async def test_compaction_commits_once_before_retries_and_preserves_previous_run(self):
        previous = AgentRun("Old answer", "completed", 1, [
            {"role": "system", "content": "System"}, {"role": "user", "content": "Old"},
            {"role": "assistant", "content": "Old answer"},
        ])
        original = deepcopy(previous)
        estimator = Mock()
        estimator.estimate.side_effect = [
            ContextEstimate(estimated_input_tokens=100, method="fake"),
            ContextEstimate(estimated_input_tokens=5, method="fake"),
        ]
        self.model.generate.side_effect = [ModelError("timeout", category="timeout", retryable=True), response()]
        limits = RunLimits(
            max_input_tokens=10,
            compaction=CompactionPolicy(mode="drop_oldest_turns", keep_recent_completed_turns=0),
            retry=RetryPolicy(max_retries=1, base_delay_seconds=0, max_delay_seconds=0),
        )
        result = await self.run_turn(limits=limits, previous_run=previous, context_estimator=estimator)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual([m["content"] for m in result.messages], ["System", "Task", "Done"])
        self.assertEqual(previous, original)
        self.assertEqual(estimator.estimate.call_count, 2)
        self.assertEqual(sum(event.kind == "context_compacted" for event in self.events), 1)
        self.assertEqual(self.model.generate.await_count, 2)
