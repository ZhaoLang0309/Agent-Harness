import json

from openai.types.chat import (
    ChatCompletionMessageParam,
    ChatCompletionToolParam
)

def serialized_request_size(
        *,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam]
) -> int:
    content = json.dumps(
        {
            "messages": messages,
            "tools": tools
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False
    )
    return len(content.encode("utf-8"))