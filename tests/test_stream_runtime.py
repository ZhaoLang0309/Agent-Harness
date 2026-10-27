"""Exercise owned streaming attempts through the real async agent loop."""

import asyncio
import json
import unittest
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import AsyncMock, Mock

from openai.types.chat import ChatCompletion

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.context import ContextEstimate
from agent_harness.permissions import PermissionDecision
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event
from test_stream_assembly import USAGE, chunk, tool


def final_response():
    return ChatCompletion(id="response", model="fake", created=0, object="chat.completion",
                          choices=[{"index": 0, "finish_reason": "stop",
                                    "message": {"role": "assistant", "content": "Done"}}])


class FakeStreamingModel:
    def __init__(self, *plans):
        self.plans = list(plans)
        self.opened = 0
        self.closed = 0
        self.requests = []
        self.close_started = asyncio.Event()
        self.release_close = None
        self.close_error = None
        self.close = Mock()
        self.generate = AsyncMock(return_value=final_response())

    @asynccontextmanager
    async def stream(self, messages, *, tools=None):
        self.opened += 1
        self.requests.append(deepcopy(messages))
        plan = self.plans.pop(0)
        if isinstance(plan, Exception):
            raise plan

        async def frames():
            for item in plan:
                if callable(item):
                    item = await item()
                if isinstance(item, Exception):
                    raise item
                if item is not None:
                    yield item

        iterator = frames()
        try:
            yield iterator
        finally:
            await iterator.aclose()
            self.close_started.set()
            if self.release_close is not None:
                await self.release_close.wait()
            self.closed += 1
            if self.close_error is not None:
                raise self.close_error


class Arguments(ToolArguments):
    value: str = "default"


class StreamRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"observed": True})
        self.registry.register(name="record", description="Record", arguments_model=Arguments)(self.handler)
        self.signal = Event()
        self.events, self.deltas = [], []

    async def run_turn(self, model, *, limits=None, observer=None, on_text_delta=None, **kwargs):
        return await run_agent_async(
            user_input="Task", system_prompt="System", context=ToolContext(self.workspace),
            tool_registry=self.registry, model=model, limits=limits or RunLimits(),
            cancel_event=self.signal, on_event=observer or self.events.append,
            stream=True, on_text_delta=on_text_delta if on_text_delta is not None else self.deltas.append,
            **kwargs,
        )

    def retry_limits(self):
        return RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=0, max_delay_seconds=0))

    async def test_streamed_text_and_usage_are_committed_once_after_close(self):
        model = FakeStreamingModel([chunk({"content": "Hel"}), chunk({"content": "lo"}),
                                    chunk(finish="stop", usage=USAGE)])
        result = await self.run_turn(model)
        self.assertEqual(result.answer, "Hello")
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(result.usage.total_tokens, 5)
        self.assertEqual(result.usage.reported_calls, 1)
        self.assertEqual([item.text for item in self.deltas], ["Hel", "lo"])
        self.assertTrue(all((item.step, item.attempt) == (1, 1) for item in self.deltas))
        self.assertTrue(all(item.run_id == self.events[0].run_id for item in self.deltas))
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_response", "run_finished"])
        self.assertEqual(model.closed, 1)
        model.generate.assert_not_called()
        model.close.assert_not_called()
        with self.assertRaises(FrozenInstanceError):
            self.deltas[0].text = "Changed"
        for event in self.events:
            self.assertNotIn("Hello", serialize_agent_event(event=event))

    async def test_usage_only_trailer_and_missing_usage_preserve_coverage(self):
        for trailer in [False, True]:
            with self.subTest(trailer=trailer):
                plan = [chunk({"content": "Done"}, finish="stop")]
                if trailer:
                    plan.append(chunk(empty=True, usage=USAGE))
                result = await self.run_turn(FakeStreamingModel(plan))
                self.assertEqual(result.usage.reported_calls, int(trailer))
                self.assertEqual(result.usage.missing_calls, int(not trailer))

    async def test_open_failure_before_payload_can_retry(self):
        error = ModelError("timeout", category="timeout", retryable=True)
        model = FakeStreamingModel(error, [chunk({"content": "Done"}, finish="stop")])
        result = await self.run_turn(model, limits=self.retry_limits())
        self.assertEqual(result.answer, "Done")
        self.assertEqual((model.opened, model.closed), (2, 1))
        self.assertEqual(self.deltas[0].attempt, 2)
        self.assertEqual([e.attempt for e in self.events if e.kind == "model_request"], [1, 2])

    async def test_role_only_before_transport_failure_still_allows_retry(self):
        model = FakeStreamingModel(
            [chunk({"role": "assistant"}), ModelError("timeout", category="timeout", retryable=True)],
            [chunk({"content": "Done"}, finish="stop")],
        )
        result = await self.run_turn(model, limits=self.retry_limits())
        self.assertEqual(result.answer, "Done")
        self.assertEqual(model.closed, 2)
        self.assertEqual([item.text for item in self.deltas], ["Done"])

    async def test_failure_after_text_propagates_original_without_replay_or_history_commit(self):
        error = ModelError("timeout", category="timeout", retryable=True)
        model = FakeStreamingModel([chunk({"content": "partial"}), error])
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(model, limits=self.retry_limits())
        self.assertIs(caught.exception, error)
        self.assertEqual((model.opened, model.closed), (1, 1))
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])
        self.assertTrue(self.events[-1].retryable)
        self.assertEqual([item.text for item in self.deltas], ["partial"])
        self.handler.assert_not_called()

    async def test_tool_payload_without_visible_text_also_disables_retry(self):
        error = ModelError("timeout", category="timeout", retryable=True)
        model = FakeStreamingModel([chunk({"tool_calls": [tool(name="record")]}), error])
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(model, limits=self.retry_limits())
        self.assertIs(caught.exception, error)
        self.assertEqual(model.opened, 1)
        self.assertEqual(self.deltas, [])
        self.handler.assert_not_called()

    async def test_observer_model_error_is_not_classified_or_retried(self):
        error = ModelError("observer", category="timeout", retryable=True)
        model = FakeStreamingModel([chunk({"content": "partial"})])
        def observe(delta):
            raise error
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(model, limits=self.retry_limits(), on_text_delta=observe)
        self.assertIs(caught.exception, error)
        self.assertEqual([event.kind for event in self.events], ["model_request"])
        self.assertEqual(model.closed, 1)

    async def test_observer_error_remains_primary_if_stream_close_also_fails(self):
        original = RuntimeError("observer")
        model = FakeStreamingModel([chunk({"content": "partial"})])
        model.close_error = OSError("close")
        def observe(delta):
            raise original
        with self.assertRaises(RuntimeError) as caught:
            await self.run_turn(model, on_text_delta=observe)
        self.assertIs(caught.exception, original)
        self.assertEqual([event.kind for event in self.events], ["model_request"])

    async def test_callback_cancel_discards_even_terminal_chunk_until_collection_completes(self):
        model = FakeStreamingModel([chunk({"content": "Done"}, finish="stop", usage=USAGE)])
        def observe(delta):
            self.signal.set()
        result = await self.run_turn(model, on_text_delta=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.model_calls, 0)
        self.assertEqual([message["role"] for message in result.messages], ["system", "user"])
        self.assertEqual(result.usage.reported_calls, 0)
        self.assertEqual(model.closed, 1)
        self.assertEqual([event.kind for event in self.events], ["model_request", "run_finished"])

    async def test_cancel_while_waiting_for_next_chunk_closes_and_retains_prior_session(self):
        started = asyncio.Event()
        async def pause():
            started.set()
            await asyncio.sleep(10)
        previous = AgentRun("Old answer", "completed", 1, [
            {"role": "system", "content": "System"}, {"role": "user", "content": "Old"},
            {"role": "assistant", "content": "Old answer"},
        ])
        original = deepcopy(previous)
        path = self.workspace / "session.json"
        save_session(path=path, run=previous)
        saved = path.read_bytes()
        model = FakeStreamingModel([chunk({"content": "partial"}), pause])
        baseline = set(asyncio.all_tasks())
        task = asyncio.create_task(self.run_turn(model, previous_run=previous))
        await asyncio.wait_for(started.wait(), 1)
        self.signal.set()
        result = await asyncio.wait_for(task, 1)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.messages, original.messages + [{"role": "user", "content": "Task"}])
        self.assertEqual(previous, original)
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(model.closed, 1)
        self.assertEqual(set(asyncio.all_tasks()), baseline)

    async def test_repeated_external_cancel_waits_for_stream_close(self):
        started = asyncio.Event()
        async def pause():
            started.set()
            await asyncio.sleep(10)
        model = FakeStreamingModel([pause])
        model.release_close = asyncio.Event()
        self.addCleanup(model.release_close.set)
        task = asyncio.create_task(self.run_turn(model))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        await asyncio.wait_for(model.close_started.wait(), 1)
        task.cancel()
        self.assertFalse(task.done())
        model.release_close.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(model.closed, 1)
        self.assertTrue(self.signal.is_set())
        self.assertEqual([event.kind for event in self.events], ["model_request"])

    async def test_external_cancel_is_not_reclassified_if_close_fails(self):
        started = asyncio.Event()
        async def pause():
            started.set()
            await asyncio.sleep(10)
        model = FakeStreamingModel([pause])
        model.close_error = OSError("close")
        task = asyncio.create_task(self.run_turn(model))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.signal.is_set())
        self.assertEqual([event.kind for event in self.events], ["model_request"])

    async def test_valid_tool_is_not_dispatched_until_eof_and_stream_close(self):
        waiting, release = asyncio.Event(), asyncio.Event()
        async def pause():
            waiting.set()
            await release.wait()
        model = FakeStreamingModel(
            [chunk({"tool_calls": [tool(name="record")]}), chunk(finish="tool_calls"), pause],
            [chunk({"content": "Done"}, finish="stop")],
        )
        def handler(context, arguments):
            self.assertGreaterEqual(model.closed, 1)
            return {}
        self.handler.side_effect = handler
        policy = Mock(return_value=PermissionDecision(allowed=True, reason="Allowed"))
        task = asyncio.create_task(self.run_turn(model, permission_policy=policy))
        try:
            await asyncio.wait_for(waiting.wait(), 1)
            self.handler.assert_not_called()
            policy.assert_not_called()
        finally:
            release.set()
        result = await task
        self.assertEqual((result.model_calls, result.tool_calls), (2, 1))
        self.handler.assert_called_once()
        policy.assert_called_once()

    async def test_invalid_json_reaches_existing_dispatch_only_after_complete_assembly(self):
        model = FakeStreamingModel(
            [chunk({"tool_calls": [tool(name="record", arguments="invalid JSON")]}, finish="tool_calls")],
            [chunk({"content": "Recovered"}, finish="stop")],
        )
        result = await self.run_turn(model)
        self.assertEqual(result.answer, "Recovered")
        feedback = next(message for message in result.messages if message["role"] == "tool")
        self.assertEqual(json.loads(feedback["content"])["error"]["code"], "invalid_arguments")
        self.handler.assert_not_called()

    async def test_silent_eof_has_no_response_or_tools_and_does_not_retry(self):
        model = FakeStreamingModel([chunk({"tool_calls": [tool(name="record")]})])
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(model, limits=self.retry_limits())
        self.assertEqual(caught.exception.category, "invalid_response")
        self.assertEqual(model.opened, 1)
        self.handler.assert_not_called()
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])

    async def test_length_keeps_existing_incomplete_response_semantics(self):
        model = FakeStreamingModel([chunk({"content": "partial"}, finish="length", usage=USAGE)])
        result = await self.run_turn(model)
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(result.usage.total_tokens, 5)
        self.handler.assert_not_called()

    async def test_successful_stream_session_round_trip(self):
        result = await self.run_turn(FakeStreamingModel([chunk({"content": "Done"}, finish="stop")]))
        path = self.workspace / "session.json"
        save_session(path=path, run=result)
        self.assertEqual(load_session(path=path), result)

    async def test_falsey_presentation_callback_is_still_called(self):
        captured = []
        class Observer:
            def __bool__(self):
                return False
            def __call__(self, delta):
                captured.append(delta.text)
        await self.run_turn(FakeStreamingModel([chunk({"content": "Done"}, finish="stop")]), on_text_delta=Observer())
        self.assertEqual(captured, ["Done"])

    async def test_concurrent_stream_cancel_does_not_close_or_mix_peer(self):
        started_a, started_b, release_b = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def pause_a():
            started_a.set()
            await asyncio.sleep(10)
        async def pause_b():
            started_b.set()
            await release_b.wait()
        model = FakeStreamingModel([chunk({"content": "A"}), pause_a],
                                   [chunk({"content": "B"}), pause_b, chunk(finish="stop")])
        signal_b = Event()
        events_b, deltas_b = [], []
        task_a = asyncio.create_task(self.run_turn(model))
        await asyncio.wait_for(started_a.wait(), 1)
        task_b = asyncio.create_task(run_agent_async(
            user_input="Peer", system_prompt="System", model=model, context=ToolContext(self.workspace),
            tool_registry=self.registry, limits=RunLimits(), cancel_event=signal_b,
            on_event=events_b.append, stream=True, on_text_delta=deltas_b.append,
        ))
        try:
            await asyncio.wait_for(started_b.wait(), 1)
            task_a.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task_a
            self.assertFalse(task_b.done())
            self.assertFalse(signal_b.is_set())
            self.assertEqual(model.closed, 1)
        finally:
            release_b.set()
            await asyncio.gather(task_a, task_b, return_exceptions=True)
        self.assertEqual(task_b.result().answer, "B")
        self.assertEqual([delta.text for delta in deltas_b], ["B"])
        self.assertNotEqual(self.deltas[0].run_id, deltas_b[0].run_id)
        self.assertEqual(model.closed, 2)
        model.close.assert_not_called()

    async def test_invalid_mode_options_fail_before_any_context_or_request_event(self):
        class CompleteOnly:
            async def generate(self, messages, *, tools=None):
                raise AssertionError("Unexpected request")
        for options in [{"stream": True}, {"on_text_delta": self.deltas.append}, {"stream": "yes"}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                await run_agent_async(
                    user_input="Task", system_prompt="System", model=CompleteOnly(),
                    context=ToolContext(self.workspace), tool_registry=self.registry, limits=RunLimits(),
                    on_event=self.events.append, **options,
                )
        self.assertEqual(self.events, [])

    async def test_complete_mode_still_uses_generate_and_no_stream(self):
        model = FakeStreamingModel()
        result = await run_agent_async(
            user_input="Task", system_prompt="System", model=model, context=ToolContext(self.workspace),
            tool_registry=self.registry, limits=RunLimits(),
        )
        self.assertEqual(result.answer, "Done")
        self.assertEqual(model.opened, 0)
        model.generate.assert_awaited_once()

    async def test_pre_cancel_never_opens_stream(self):
        self.signal.set()
        model = FakeStreamingModel()
        result = await self.run_turn(model)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(model.opened, 0)

    async def test_context_and_estimation_are_not_repeated_by_stream_retry(self):
        estimator = Mock()
        estimator.estimate.return_value = ContextEstimate(estimated_input_tokens=1, method="fake")
        model = FakeStreamingModel(ModelError("timeout", category="timeout", retryable=True),
                                   [chunk({"content": "Done"}, finish="stop")])
        await self.run_turn(model, limits=self.retry_limits(), context_estimator=estimator)
        estimator.estimate.assert_called_once()

    async def test_retry_on_followup_stream_does_not_repeat_completed_tool_or_policy(self):
        model = FakeStreamingModel(
            [chunk({"tool_calls": [tool(name="record")]}, finish="tool_calls")],
            ModelError("timeout", category="timeout", retryable=True),
            [chunk({"content": "Done"}, finish="stop")],
        )
        policy = Mock(return_value=PermissionDecision(allowed=True, reason="Allowed"))
        result = await self.run_turn(model, limits=self.retry_limits(), permission_policy=policy)
        self.assertEqual((result.model_calls, result.tool_calls), (2, 1))
        self.assertEqual(result.usage.missing_calls, 2)
        self.handler.assert_called_once()
        policy.assert_called_once()
        self.assertEqual((self.deltas[0].step, self.deltas[0].attempt), (2, 2))
        self.assertEqual([event.attempt for event in self.events if event.kind == "model_request"], [1, 1, 2])

    async def test_complete_and_stream_modes_have_identical_outcomes_and_lifecycle_fields(self):
        complete_events = []
        complete = await run_agent_async(
            user_input="Task", system_prompt="System", model=FakeStreamingModel(),
            context=ToolContext(self.workspace), tool_registry=self.registry, limits=RunLimits(),
            on_event=complete_events.append,
        )
        streamed = await self.run_turn(FakeStreamingModel([chunk({"content": "Done"}, finish="stop")]))
        self.assertEqual(streamed, complete)
        def normalize(events):
            return [{key: value for key, value in asdict(event).items() if key not in {"run_id", "elapsed_seconds"}}
                    for event in events]
        self.assertEqual(normalize(self.events), normalize(complete_events))

    async def test_close_failure_prevents_commit_and_is_not_retried_after_payload(self):
        original = OSError("PRIVATE close failure")
        model = FakeStreamingModel([chunk({"content": "Done"}, finish="stop")])
        model.close_error = original
        with self.assertRaises(OSError) as caught:
            await self.run_turn(model, limits=self.retry_limits())
        self.assertIs(caught.exception, original)
        self.assertEqual(model.opened, 1)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])
        self.assertNotIn("PRIVATE", self.events[-1].message)

    async def test_cooperative_cancel_remains_cancelled_when_close_also_fails(self):
        model = FakeStreamingModel([chunk({"content": "partial"})])
        model.close_error = OSError("close")
        def observe(delta):
            self.signal.set()
        result = await self.run_turn(model, on_text_delta=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.model_calls, 0)
        self.assertEqual([event.kind for event in self.events], ["model_request", "run_finished"])

    async def test_request_observer_failure_never_opens_or_retries_stream(self):
        original = ModelError("observer", category="timeout", retryable=True)
        model = FakeStreamingModel()
        def observe(event):
            raise original
        with self.assertRaises(ModelError) as caught:
            await self.run_turn(model, limits=self.retry_limits(), observer=observe)
        self.assertIs(caught.exception, original)
        self.assertEqual(model.opened, 0)
