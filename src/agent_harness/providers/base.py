from typing import Protocol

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