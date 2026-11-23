"""Check SDK stream ownership with mocked clients and asynchronous reads."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx2
from openai import APIConnectionError, APITimeoutError, NOT_GIVEN

from agent_harness.async_support import OperationCancelled, await_cancellable
from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
from agent_harness.providers.base import ModelError
from threading import Event
from test_stream_assembly import chunk


class SDKStream:
    def __init__(self, items):
        self.items = iter(items)
        self.close = AsyncMock()

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            item = next(self.items)
        except StopIteration:
            raise StopAsyncIteration
        if callable(item):
            item = await item()
        if isinstance(item, Exception):
            raise item
        return item


class StreamingProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Mock()
        self.client.close = AsyncMock()
        self.client.chat.completions.create = AsyncMock()
        self.factory = self.enterContext(patch(
            "agent_harness.providers.async_deepseek.AsyncOpenAI", return_value=self.client,
        ))
        self.model = AsyncDeepSeekModel(api_key="offline-test-key", model="offline")
        self.messages = [{"role": "user", "content": "Task"}]
        self.request = httpx2.Request("POST", "https://example.invalid")

    async def test_stream_options_and_normal_close_do_not_close_owner_client(self):
        items = [chunk({"content": "Done"}, finish="stop")]
        sdk = SDKStream(items)
        self.client.chat.completions.create.return_value = sdk
        async with self.model.stream(self.messages, tools=[]) as chunks:
            self.assertEqual([item async for item in chunks], items)
        sdk.close.assert_awaited_once()
        self.client.close.assert_not_called()
        self.client.chat.completions.create.assert_awaited_once_with(
            model="offline", messages=self.messages, tools=NOT_GIVEN, max_tokens=4096,
            stream=True, stream_options={"include_usage": True}, response_format=NOT_GIVEN,
            extra_body={"thinking": {"type": "disabled"}},
        )
        self.assertEqual(self.factory.call_args.kwargs["max_retries"], 0)

    async def test_empty_messages_never_open_request(self):
        with self.assertRaises(ValueError):
            async with self.model.stream([]):
                self.fail("Unexpected stream")
        self.client.chat.completions.create.assert_not_called()

    async def test_open_error_uses_shared_classification(self):
        source = APITimeoutError(request=self.request)
        self.client.chat.completions.create.side_effect = source
        with self.assertRaises(ModelError) as caught:
            async with self.model.stream(self.messages):
                self.fail("Unexpected stream")
        self.assertEqual(caught.exception.category, "timeout")
        self.assertIs(caught.exception.__cause__, source)

    async def test_read_error_is_classified_and_closed(self):
        source = APIConnectionError(request=self.request, message="PRIVATE")
        sdk = SDKStream([source])
        self.client.chat.completions.create.return_value = sdk
        with self.assertRaises(ModelError) as caught:
            async with self.model.stream(self.messages) as chunks:
                await anext(chunks)
        self.assertEqual(caught.exception.category, "connection_error")
        self.assertIs(caught.exception.__cause__, source)
        self.assertNotIn("PRIVATE", str(caught.exception))
        sdk.close.assert_awaited_once()

    async def test_consumer_api_error_is_not_reclassified(self):
        source = APIConnectionError(request=self.request, message="consumer")
        sdk = SDKStream([])
        self.client.chat.completions.create.return_value = sdk
        with self.assertRaises(APIConnectionError) as caught:
            async with self.model.stream(self.messages):
                raise source
        self.assertIs(caught.exception, source)
        sdk.close.assert_awaited_once()

    async def test_consumer_error_remains_primary_when_close_also_raises(self):
        source = RuntimeError("consumer")
        sdk = SDKStream([])
        sdk.close.side_effect = OSError("close")
        self.client.chat.completions.create.return_value = sdk
        with self.assertRaises(RuntimeError) as caught:
            async with self.model.stream(self.messages):
                raise source
        self.assertIs(caught.exception, source)
        self.assertIn("Stream cleanup also failed.", source.__notes__)
        sdk.close.assert_awaited_once()

    async def test_normal_exit_close_error_is_not_suppressed(self):
        source = OSError("close")
        sdk = SDKStream([])
        sdk.close.side_effect = source
        self.client.chat.completions.create.return_value = sdk
        with self.assertRaises(OSError) as caught:
            async with self.model.stream(self.messages):
                pass
        self.assertIs(caught.exception, source)

    async def test_early_consumer_exit_closes_iterator_and_response(self):
        sdk = SDKStream([chunk({"content": "one"}), chunk({"content": "two"})])
        self.client.chat.completions.create.return_value = sdk
        async with self.model.stream(self.messages) as chunks:
            await anext(chunks)
        sdk.close.assert_awaited_once()
        with self.assertRaises(StopAsyncIteration):
            await anext(chunks)

    async def test_owned_cancel_during_read_waits_for_response_close(self):
        started, close_done = asyncio.Event(), asyncio.Event()
        async def pause():
            started.set()
            await asyncio.sleep(10)
        async def close():
            await asyncio.sleep(0.01)
            close_done.set()
        sdk = SDKStream([pause])
        sdk.close.side_effect = close
        self.client.chat.completions.create.return_value = sdk
        cancel = Event()
        async def consume():
            async with self.model.stream(self.messages) as chunks:
                await anext(chunks)
        task = asyncio.create_task(await_cancellable(consume, cancel_event=cancel))
        await asyncio.wait_for(started.wait(), 1)
        cancel.set()
        with self.assertRaises(OperationCancelled):
            await asyncio.wait_for(task, 1)
        self.assertTrue(close_done.is_set())
        sdk.close.assert_awaited_once()
        self.client.close.assert_not_called()

    async def test_cancel_during_normal_exit_waits_for_already_started_close(self):
        for external in [False, True]:
            with self.subTest(external=external):
                closing, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
                self.addCleanup(release.set)
                async def close():
                    closing.set()
                    await release.wait()
                    closed.set()
                sdk = SDKStream([])
                sdk.close.side_effect = close
                self.client.chat.completions.create.return_value = sdk
                cancel = Event()
                async def consume():
                    async with self.model.stream(self.messages):
                        pass
                task = asyncio.create_task(await_cancellable(consume, cancel_event=cancel))
                await asyncio.wait_for(closing.wait(), 1)
                if external:
                    task.cancel()
                    await asyncio.sleep(0)
                    task.cancel()
                else:
                    cancel.set()
                    await asyncio.sleep(0.07)
                self.assertFalse(task.done())
                release.set()
                with self.assertRaises(asyncio.CancelledError if external else OperationCancelled):
                    await asyncio.wait_for(task, 1)
                self.assertTrue(closed.is_set())
                sdk.close.assert_awaited_once()
