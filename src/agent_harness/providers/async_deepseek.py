import os
from types import TracebackType
from typing import Self

from openai import APIError, NOT_GIVEN, AsyncOpenAI
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
)

from agent_harness.providers.base import ModelError
from agent_harness.providers.errors import classify_api_error
from agent_harness.validation import require_nonblank_string


class AsyncDeepSeekModel:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://api.deepseek.com",
        timeout: float = 60.0,
        max_tokens: int = 4096,
    ) -> None:
        resolved_api_key = require_nonblank_string(
            api_key or os.getenv("DEEPSEEK_API_KEY"),
            name="DEEPSEEK_API_KEY",
        )
        self.model = (
            model
            or os.getenv("DEEPSEEK_MODEL")
            or "deepseek-flash"
        )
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