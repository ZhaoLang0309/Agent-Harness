"""Exercise the async adapter using a mocked SDK client only."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx2
from openai import APITimeoutError, NOT_GIVEN
from openai.types.chat import ChatCompletion

from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
from agent_harness.providers.base import ModelError


class AsyncProviderTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = Mock()
        self.client.close = AsyncMock()
        self.client.chat.completions.create = AsyncMock()
        self.factory = self.enterContext(patch(
            "agent_harness.providers.async_deepseek.AsyncOpenAI", return_value=self.client))
        self.model = AsyncDeepSeekModel(api_key="offline-test-key", model="offline")
        self.messages = [{"role": "user", "content": "Task"}]
        self.response = ChatCompletion(
            id="fake", object="chat.completion", created=0, model="fake",
            choices=[{"index": 0, "finish_reason": "stop",
                      "message": {"role": "assistant", "content": "Done"}}],
        )

    async def test_generate_awaits_client_and_disables_sdk_retries(self):
        self.client.chat.completions.create.return_value = self.response
        self.assertIs(await self.model.generate(self.messages, tools=[]), self.response)
        self.assertEqual(self.factory.call_args.kwargs["max_retries"], 0)
        self.client.chat.completions.create.assert_awaited_once_with(
            model="offline", messages=self.messages, tools=NOT_GIVEN,
            max_tokens=4096, stream=False, response_format=NOT_GIVEN, extra_body={"thinking": {"type": "disabled"}},
        )

    async def test_empty_messages_never_reach_client(self):
        with self.assertRaises(ValueError):
            await self.model.generate([])
        self.client.chat.completions.create.assert_not_called()

    async def test_timeout_uses_shared_safe_classification_and_preserves_cause(self):
        source = APITimeoutError(request=httpx2.Request("POST", "https://example.invalid"))
        self.client.chat.completions.create.side_effect = source
        with self.assertRaises(ModelError) as caught:
            await self.model.generate(self.messages)
        self.assertEqual(caught.exception.category, "timeout")
        self.assertTrue(caught.exception.retryable)
        self.assertIs(caught.exception.__cause__, source)

    async def test_cancelled_request_propagates_without_error_conversion(self):
        started, cleaned = asyncio.Event(), asyncio.Event()
        async def request(**kwargs):
            started.set()
            try:
                await asyncio.sleep(10)
            finally:
                cleaned.set()
        self.client.chat.completions.create.side_effect = request
        task = asyncio.create_task(self.model.generate(self.messages))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(cleaned.is_set())
        self.client.close.assert_not_called()

    async def test_empty_choices_are_invalid_response(self):
        self.response.choices = []
        self.client.chat.completions.create.return_value = self.response
        with self.assertRaises(ModelError) as caught:
            await self.model.generate(self.messages)
        self.assertEqual(caught.exception.category, "invalid_response")
        self.assertFalse(caught.exception.retryable)

    async def test_owner_context_closes_client_after_body_error(self):
        error = RuntimeError("body failed")
        with self.assertRaises(RuntimeError) as caught:
            async with self.model as entered:
                self.assertIs(entered, self.model)
                raise error
        self.assertIs(caught.exception, error)
        self.client.close.assert_awaited_once()


    async def test_json_output_preserves_tool_calls_and_requests_json_from_provider(self):
        model = AsyncDeepSeekModel(api_key="offline-test-key", model="offline", json_output=True)
        self.response.choices[0].finish_reason = "tool_calls"
        self.response.choices[0].message.content = None
        from openai.types.chat import ChatCompletionMessageFunctionToolCall

        self.response.choices[0].message.tool_calls = [ChatCompletionMessageFunctionToolCall(
            id="lookup", type="function", function={"name": "knowledge_lookup", "arguments": "{}"})]
        tools = [{"type": "function", "function": {"name": "knowledge_lookup", "parameters": {}}}]
        self.client.chat.completions.create.return_value = self.response
        self.assertIs(await model.generate(self.messages, tools=tools), self.response)
        options = self.client.chat.completions.create.call_args.kwargs
        self.assertEqual(options["response_format"], {"type": "json_object"})
        self.assertEqual(options["tools"], tools)
