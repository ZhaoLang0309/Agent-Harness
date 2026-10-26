"""Check cancellation ownership using fake models and bounded local workers."""

import asyncio
import gc
import json
import time
import unittest
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import AsyncMock, Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import async_agent_loop, async_model_call
from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.async_support import OperationCancelled, await_cancellable, run_sync_owned
from agent_harness.config import RunLimits
from agent_harness.retry import RetryPolicy
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


def completion(*calls):
    message = {"role": "assistant", "content": "Done"}
    if calls:
        message = {"role": "assistant", "tool_calls": [
            {"id": call_id, "type": "function", "function": {
                "name": "record", "arguments": "{}",
            }} for call_id in calls
        ]}
    return ChatCompletion(
        id="fake", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": "tool_calls" if calls else "stop", "message": message}],
    )


async def wait_until(predicate, timeout=1):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.001)


async def fake_request_gateway(*, model, messages, tools, cancel_event, **kwargs):
    """Isolate loop ownership tests from the separately tested retry layer."""
    try:
        result = await await_cancellable(
            lambda: model.generate(messages=messages, tools=tools),
            cancel_event=cancel_event,
        )
    except OperationCancelled:
        return None
    return result, 0.0, 1


class AsyncSupportTests(unittest.IsolatedAsyncioTestCase):
    async def test_success_leaves_no_owned_tasks(self):
        original = set(asyncio.all_tasks())
        self.assertEqual(await await_cancellable(
            lambda: asyncio.sleep(0, result=7), cancel_event=Event()), 7)
        self.assertEqual(set(asyncio.all_tasks()), original)

    async def test_precancel_never_creates_operation(self):
        signal = Event()
        signal.set()
        factory = Mock()
        with self.assertRaises(OperationCancelled):
            await await_cancellable(factory, cancel_event=signal)
        factory.assert_not_called()

    async def test_native_error_identity_and_cleanup(self):
        error = ValueError("original")
        async def operation():
            raise error
        original = set(asyncio.all_tasks())
        with self.assertRaises(ValueError) as caught:
            await await_cancellable(operation, cancel_event=Event())
        self.assertIs(caught.exception, error)
        self.assertEqual(set(asyncio.all_tasks()), original)

    async def test_signal_cancels_native_request_and_waits_for_finally(self):
        signal, cleaned = Event(), Event()
        started = asyncio.Event()
        async def operation():
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                await asyncio.sleep(0.01)
                cleaned.set()
        task = asyncio.create_task(await_cancellable(operation, cancel_event=signal))
        await started.wait()
        signal.set()
        with self.assertRaises(OperationCancelled):
            await asyncio.wait_for(task, 1)
        self.assertTrue(cleaned.is_set())

    async def test_repeated_external_cancel_cannot_abandon_native_cleanup(self):
        cleaned = Event()
        started, cleaning = asyncio.Event(), asyncio.Event()
        async def operation():
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                cleaning.set()
                await asyncio.sleep(0.03)
                cleaned.set()
        task = asyncio.create_task(await_cancellable(operation, cancel_event=Event()))
        await started.wait()
        task.cancel()
        await cleaning.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(cleaned.is_set())

    async def test_thread_does_not_block_loop_and_returns_original_value(self):
        started, release = Event(), Event()
        def operation():
            started.set()
            if not release.wait(1):
                raise AssertionError("worker was not released")
            return 7
        task = asyncio.create_task(run_sync_owned(operation, cancel_event=Event()))
        try:
            await wait_until(started.is_set)
            self.assertFalse(task.done())
        finally:
            release.set()
        self.assertEqual(await task, 7)

    async def test_repeated_cancel_sets_signal_and_joins_worker(self):
        signal, started, cleaned = Event(), Event(), Event()
        def operation():
            started.set()
            signal.wait(1)
            time.sleep(0.03)
            cleaned.set()
        task = asyncio.create_task(run_sync_owned(operation, cancel_event=signal))
        await wait_until(started.is_set)
        task.cancel()
        await asyncio.sleep(0.005)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(signal.is_set())
        self.assertTrue(cleaned.is_set())

    async def test_precancel_does_not_submit_sync_operation(self):
        signal = Event()
        signal.set()
        operation = Mock()
        with self.assertRaises(OperationCancelled):
            await run_sync_owned(operation, cancel_event=signal)
        operation.assert_not_called()


class AsyncModelCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_request_uses_coroutine_factory_and_cancellation_signal(self):
        model = Mock()
        model.generate = AsyncMock(return_value=completion())
        with warnings.catch_warnings(record=True) as captured:
            try:
                result = await async_model_call.generate_with_retries_async(
                    model=model, messages=[{"role": "user", "content": "Task"}],
                    tools=[], run_id="run", step=1, retry_policy=RetryPolicy(), cancel_event=Event(),
                )
            finally:
                gc.collect()
        self.assertEqual(result[0], completion())
        model.generate.assert_awaited_once()
        self.assertFalse([warning for warning in captured if issubclass(warning.category, RuntimeWarning)])

    async def test_precancel_sends_no_request(self):
        signal = Event()
        signal.set()
        model = Mock(generate=AsyncMock())
        result = await async_model_call.generate_with_retries_async(
            model=model, messages=[], tools=[], run_id="run", step=1,
            retry_policy=RetryPolicy(), cancel_event=signal,
        )
        self.assertIsNone(result)
        model.generate.assert_not_called()

    async def test_retry_delay_yields_to_other_tasks_and_awaits_sleep(self):
        progressed = Event()
        async def peer():
            await asyncio.sleep(0)
            progressed.set()
        other = asyncio.create_task(peer())
        with warnings.catch_warnings(record=True) as captured:
            result = await async_model_call.wait_for_retry_async(delay_seconds=0.03, cancel_event=Event())
        progressed_during_wait = progressed.is_set()
        await other
        self.assertTrue(result)
        self.assertTrue(progressed_during_wait, "Retry delay blocked the event loop")
        self.assertFalse([warning for warning in captured if issubclass(warning.category, RuntimeWarning)])


class EmptyArguments(ToolArguments):
    pass


class AsyncLoopOwnershipTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.workspace)
        self.registry = ToolRegistry()

    async def run_agent(self, model, *, signal=None, events=None, user_input="Task"):
        return await async_agent_loop.run_agent_async(
            user_input=user_input, model=model, context=self.context, system_prompt="System",
            tool_registry=self.registry, limits=RunLimits(), cancel_event=signal,
            on_event=events.append if events is not None else None,
        )

    async def test_public_async_entry_completes_without_adapter_patches(self):
        model = Mock(generate=AsyncMock(return_value=completion()))
        with warnings.catch_warnings(record=True):
            try:
                result = await self.run_agent(model)
            finally:
                gc.collect()
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.model_calls, 1)
        model.close.assert_not_called()

    async def test_external_model_cancel_sets_run_signal_and_propagates_after_cleanup(self):
        signal, cleaned = Event(), Event()
        started = asyncio.Event()
        events = []
        async def generate(**kwargs):
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                await asyncio.sleep(0.01)
                cleaned.set()
        model = Mock(generate=AsyncMock(side_effect=generate))
        with patch.object(async_agent_loop, "generate_with_retries_async", new=fake_request_gateway):
            task = asyncio.create_task(self.run_agent(model, signal=signal, events=events))
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(cleaned.is_set())
        self.assertTrue(signal.is_set(), "External cancellation did not signal this run")
        self.assertNotIn("run_finished", [event.kind for event in events])

    async def test_cooperative_cancel_isolated_from_concurrent_peer(self):
        signal_a, signal_b = Event(), Event()
        started_a, started_b, release_b = asyncio.Event(), asyncio.Event(), asyncio.Event()
        cleaned_a = Event()
        async def generate_a(**kwargs):
            started_a.set()
            try:
                await asyncio.sleep(10)
            finally:
                cleaned_a.set()
        async def generate_b(**kwargs):
            started_b.set()
            await release_b.wait()
            return completion()
        a = Mock(generate=AsyncMock(side_effect=generate_a))
        b = Mock(generate=AsyncMock(side_effect=generate_b))
        events_a, events_b = [], []
        with patch.object(async_agent_loop, "generate_with_retries_async", new=fake_request_gateway):
            task_a = asyncio.create_task(self.run_agent(a, signal=signal_a, events=events_a, user_input="A"))
            task_b = asyncio.create_task(self.run_agent(b, signal=signal_b, events=events_b, user_input="B"))
            try:
                await asyncio.gather(started_a.wait(), started_b.wait())
                signal_a.set()
                result_a = await asyncio.wait_for(task_a, 1)
                self.assertEqual(result_a.termination_reason, "cancelled")
                self.assertTrue(cleaned_a.is_set())
                self.assertFalse(task_b.done())
                self.assertFalse(signal_b.is_set())
            finally:
                release_b.set()
                result_b = await task_b
        self.assertEqual(result_b.termination_reason, "completed")
        self.assertEqual(result_b.messages[1]["content"], "B")
        self.assertNotEqual(events_a[-1].run_id, events_b[-1].run_id)
        a.close.assert_not_called()
        b.close.assert_not_called()
        self.assertIsNone(self.context.cancel_event)

    async def test_tool_thread_cancel_waits_for_exit_and_does_not_execute_remaining_call(self):
        signal, started, exited = Event(), Event(), Event()
        calls = []
        def record(context, arguments):
            calls.append(context.cancel_event)
            started.set()
            context.cancel_event.wait(1)
            time.sleep(0.02)
            exited.set()
            return {"value": "observed"}
        self.registry.register(name="record", description="Record", arguments_model=EmptyArguments)(record)
        model = Mock(generate=AsyncMock(return_value=completion("one", "two")))
        with patch.object(async_agent_loop, "generate_with_retries_async", new=fake_request_gateway):
            task = asyncio.create_task(self.run_agent(model, signal=signal))
            await wait_until(started.is_set)
            signal.set()
            result = await asyncio.wait_for(task, 1)
        self.assertTrue(exited.is_set())
        self.assertEqual(calls, [signal])
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.tool_calls, 1)
        results = [message for message in result.messages if message["role"] == "tool"]
        self.assertEqual([message["tool_call_id"] for message in results], ["one", "two"])
        self.assertTrue(json.loads(results[0]["content"])["success"])
        self.assertEqual(json.loads(results[1]["content"])["error"]["code"], "cancelled")

    async def test_external_tool_cancel_waits_for_worker_without_finished_result(self):
        signal, started, exited = Event(), Event(), Event()
        def record(context, arguments):
            started.set()
            context.cancel_event.wait(1)
            time.sleep(0.02)
            exited.set()
            return {}
        self.registry.register(name="record", description="Record", arguments_model=EmptyArguments)(record)
        model = Mock(generate=AsyncMock(return_value=completion("one")))
        events = []
        with patch.object(async_agent_loop, "generate_with_retries_async", new=fake_request_gateway):
            task = asyncio.create_task(self.run_agent(model, signal=signal, events=events))
            await wait_until(started.is_set)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(exited.is_set())
        self.assertTrue(signal.is_set())
        self.assertNotIn("run_finished", [event.kind for event in events])

    async def test_precancelled_dispatch_never_calls_policy_or_handler(self):
        signal = Event()
        signal.set()
        handler, policy = Mock(), Mock()
        self.registry.register(name="record", description="Record", arguments_model=EmptyArguments)(handler)
        result = await execute_tool_call_async(
            call_id="one", name="record", arguments_json="{}",
            context=ToolContext(self.workspace, signal), tool_registry=self.registry, permission_policy=policy,
        )
        self.assertEqual(json.loads(result["content"])["error"]["code"], "cancelled")
        policy.assert_not_called()
        handler.assert_not_called()

    async def test_default_signals_are_distinct_and_cancelling_one_worker_leaves_peer_running(self):
        class LabelArguments(ToolArguments):
            label: str
        signals = {}
        exited = set()
        release_b = Event()
        def record(context, arguments):
            signals[arguments.label] = context.cancel_event
            if arguments.label == "A":
                context.cancel_event.wait(1)
            else:
                release_b.wait(1)
            exited.add(arguments.label)
            return {}
        self.registry.register(name="record", description="Record", arguments_model=LabelArguments)(record)
        def model(label):
            request = completion("one")
            request.choices[0].message.tool_calls[0].function.arguments = json.dumps({"label": label})
            return Mock(generate=AsyncMock(side_effect=[request, completion()]))
        with patch.object(async_agent_loop, "generate_with_retries_async", new=fake_request_gateway):
            task_a = asyncio.create_task(self.run_agent(model("A")))
            task_b = asyncio.create_task(self.run_agent(model("B")))
            try:
                await wait_until(lambda: len(signals) == 2)
                self.assertIsNot(signals["A"], signals["B"])
                task_a.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task_a
                self.assertIn("A", exited)
                self.assertFalse(signals["B"].is_set())
                self.assertFalse(task_b.done())
            finally:
                release_b.set()
                await asyncio.gather(task_a, task_b, return_exceptions=True)
        self.assertEqual(task_b.result().termination_reason, "completed")
        self.assertEqual(exited, {"A", "B"})
        self.assertIsNone(self.context.cancel_event)
