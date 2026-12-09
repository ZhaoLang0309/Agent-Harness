import os
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from types import TracebackType
from typing import Self

from openai import APIError, NOT_GIVEN, AsyncOpenAI, AsyncStream
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
    ChatCompletionChunk
)

from agent_harness.providers.base import ModelError
from agent_harness.providers.errors import classify_api_error
from agent_harness.validation import require_nonblank_string
from agent_harness.async_support import await_cleanup


DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"


class AsyncDeepSeekModel:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://api.deepseek.com",
        timeout: float = 60.0,
        max_tokens: int = 4096,
        json_output: bool = False,
    ) -> None:
        resolved_api_key = require_nonblank_string(
            api_key or os.getenv("DEEPSEEK_API_KEY"),
            name="DEEPSEEK_API_KEY",
        )
        self.model = (
            model
            or os.getenv("DEEPSEEK_MODEL")
            or DEFAULT_DEEPSEEK_MODEL
        )
        if type(json_output) is not bool:
            raise TypeError("json_output must be a bool.")
        self.json_output = json_output
        self.max_tokens = max_tokens
        self.client = AsyncOpenAI(
            api_key=resolved_api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=0,
        )

    async def generate(
        self,
        messages: list[ChatCompletionMessageParam],
        *,
        tools: list[ChatCompletionToolParam] | None = None,
    ) -> ChatCompletion:
        if not messages:
            raise ValueError("message must not be empty.")

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools if tools else NOT_GIVEN,
                max_tokens=self.max_tokens,
                response_format={"type": "json_object"} if self.json_output else NOT_GIVEN,
                stream=False,
                extra_body={"thinking": {"type": "disabled"}},
            )
        except APIError as error:
            raise classify_api_error(error=error) from error

        if not response.choices:
            raise ModelError(
                message="Model service returned no completion choices.",
                category="invalid_response",
                retryable=False,
                status_code=None,
            )

        return response

    @asynccontextmanager
    async def stream(
        self,
        messages: list[ChatCompletionMessageParam],
        *,
        tools: list[ChatCompletionToolParam] | None = None
    ) -> AsyncGenerator[AsyncIterator[ChatCompletionChunk], None]:
        if not messages:
            raise ValueError("message must not be empty.")

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools if tools else NOT_GIVEN,
                max_tokens=self.max_tokens,
                response_format={"type": "json_object"} if self.json_output else NOT_GIVEN,
                stream=True,
                stream_options={"include_usage": True},
                extra_body={"thinking": {"type": "disabled"}},
            )
        except APIError as error:
            raise classify_api_error(error=error) from error

        chunks = _iter_chunks(response)
        try:
            yield chunks
        except BaseException as error:
            try:
                await _close_stream(chunks, response)
            except Exception:
                error.add_note("Stream cleanup also failed.")
            raise
        else:
            await _close_stream(chunks, response)

    async def aclose(self) -> None:
        await self.client.close()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

async def _iter_chunks(
    response: AsyncStream[ChatCompletionChunk],
) -> AsyncGenerator[ChatCompletionChunk, None]:
    while True:
        try:
            chunk = await anext(response)
        except StopAsyncIteration:
            return
        except APIError as error:
            raise classify_api_error(error=error) from error

        yield chunk


async def _close_stream(
    chunks: AsyncGenerator[ChatCompletionChunk, None],
    response: AsyncStream[ChatCompletionChunk],
) -> None:
    async def close() -> None:
        try:
            await chunks.aclose()
        finally:
            await response.close()

    await await_cleanup(close)
