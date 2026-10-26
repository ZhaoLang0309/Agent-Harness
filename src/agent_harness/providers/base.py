from typing import Protocol, Literal

from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam
)

class ChatModel(Protocol):
    def generate(
            self,
            messages: list[ChatCompletionMessageParam],
            *,
            tools: list[ChatCompletionToolParam] | None = None,
    ) -> ChatCompletion:
        ...

type ModelErrorCategory = Literal[
        "timeout", "connection_error", "rate_limit", "server_error", 
        "authentication_error","permission_denied", "invalid_request", 
        "invalid_response", "unknown"
    ]

class ModelError(Exception):
    def __init__(
            self, 
            message: str,
            *,
            category: ModelErrorCategory,
            retryable: bool,
            status_code: int | None = None
    ):
        super().__init__(message)
        self.category = category
        self.retryable = retryable
        self.status_code = status_code

class AsyncChatModel(Protocol):
    async def generate(
            self,
            messages: list[ChatCompletionMessageParam],
            *,
            tools: list[ChatCompletionToolParam] | None = None,
    ) -> ChatCompletion:
        ...