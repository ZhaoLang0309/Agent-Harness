"""Assemble one streamed choice without executing tools or parsing arguments."""

from dataclasses import dataclass, field

from openai.types.chat import ChatCompletion, ChatCompletionChunk
from openai.types.chat.chat_completion_chunk import ChoiceDeltaToolCall
from openai.types.completion_usage import CompletionUsage
from pydantic import ValidationError

from agent_harness.providers.base import ModelError
from agent_harness.validation import (
    require_nonblank_string,
    require_nonnegative_integer,
)


_FINISH_REASONS = {"stop", "length", "tool_calls", "content_filter", "function_call"}


@dataclass
class _ToolBuffer:
    call_id: str | None = None
    call_type: str | None = None
    name_parts: list[str] = field(default_factory=list)
    argument_parts: list[str] = field(default_factory=list)
    arguments_seen: bool = False


class StreamAccumulator:
    def __init__(self) -> None:
        self._metadata: tuple[str, str, int] | None = None
        self._text_parts: list[str] = []
        self._content_seen = False
        self._tools: dict[int, _ToolBuffer] = {}
        self._finish_reason: str | None = None
        self._usage: CompletionUsage | None = None
        self._has_payload = False
        self._finalized = False

    @property
    def has_payload(self) -> bool:
        return self._has_payload

    @staticmethod
    def _invalid_response() -> ModelError:
        return ModelError(
            "Model stream returned an invalid response.",
            category="invalid_response",
            retryable=False,
        )

    def _nonblank(self, value: object) -> str:
        try:
            return require_nonblank_string(value, name="Stream field")
        except ValueError:
            raise self._invalid_response() from None

    def _nonnegative(self, value: object) -> int:
        try:
            return require_nonnegative_integer(value, name="Stream index or count")
        except ValueError:
            raise self._invalid_response() from None

    def _check_metadata(self, chunk: ChatCompletionChunk) -> None:
        metadata = (
            self._nonblank(chunk.id),
            self._nonblank(chunk.model),
            self._nonnegative(chunk.created),
        )
        if self._metadata is None:
            self._metadata = metadata
        elif metadata != self._metadata:
            raise self._invalid_response()

    def _merge_usage(self, usage: CompletionUsage | None) -> None:
        if usage is None:
            return
        if self._finish_reason is None or not isinstance(usage, CompletionUsage):
            raise self._invalid_response()

        for value in (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens):
            self._nonnegative(value)

        if self._usage is not None:
            if usage.model_dump() != self._usage.model_dump():
                raise self._invalid_response()
            return

        self._usage = usage.model_copy(deep=True)

    def _merge_tool_delta(self, fragment: ChoiceDeltaToolCall) -> None:
        if not isinstance(fragment, ChoiceDeltaToolCall):
            raise self._invalid_response()

        index = self._nonnegative(fragment.index)
        buffer = self._tools.setdefault(index, _ToolBuffer())
        self._has_payload = True

        if fragment.id is not None:
            call_id = self._nonblank(fragment.id)
            if buffer.call_id is not None and call_id != buffer.call_id:
                raise self._invalid_response()
            buffer.call_id = call_id

        if fragment.type is not None:
            if fragment.type != "function":
                raise self._invalid_response()
            if buffer.call_type is not None and fragment.type != buffer.call_type:
                raise self._invalid_response()
            buffer.call_type = fragment.type

        function = fragment.function
        if function is None:
            return

        if function.name is not None:
            if not isinstance(function.name, str):
                raise self._invalid_response()
            buffer.name_parts.append(function.name)

        if function.arguments is not None:
            if not isinstance(function.arguments, str):
                raise self._invalid_response()
            buffer.arguments_seen = True
            buffer.argument_parts.append(function.arguments)

    def add_chunk(self, chunk: ChatCompletionChunk) -> str | None:
        try:
            return self._accept_chunk(chunk)
        except (AttributeError, TypeError, ValueError):
            raise self._invalid_response() from None

    def _accept_chunk(self, chunk: ChatCompletionChunk) -> str | None:
        if self._finalized or not isinstance(chunk, ChatCompletionChunk):
            raise self._invalid_response()
        if chunk.object != "chat.completion.chunk":
            raise self._invalid_response()

        self._check_metadata(chunk)

        if not chunk.choices:
            if chunk.usage is None:
                raise self._invalid_response()
            self._merge_usage(chunk.usage)
            return None

        if self._finish_reason is not None or len(chunk.choices) != 1:
            raise self._invalid_response()

        choice = chunk.choices[0]
        if self._nonnegative(choice.index) != 0:
            raise self._invalid_response()

        delta = choice.delta
        if delta.role not in (None, "assistant"):
            raise self._invalid_response()
        if any(value is not None for value in (
            delta.function_call, delta.audio, delta.refusal,
        )):
            raise self._invalid_response()

        text = delta.content
        if text is not None:
            if not isinstance(text, str):
                raise self._invalid_response()
            self._content_seen = True
            if text:
                self._text_parts.append(text)
                self._has_payload = True

        if delta.tool_calls is not None:
            for fragment in delta.tool_calls:
                self._merge_tool_delta(fragment)

        if choice.finish_reason is not None:
            if choice.finish_reason not in _FINISH_REASONS:
                raise self._invalid_response()
            self._finish_reason = choice.finish_reason

        self._merge_usage(chunk.usage)
        return text if text else None

    def _build_tool_calls(self) -> list[dict[str, object]]:
        if sorted(self._tools) != list(range(len(self._tools))):
            raise self._invalid_response()

        calls: list[dict[str, object]] = []
        call_ids: set[str] = set()
        for index in sorted(self._tools):
            buffer = self._tools[index]
            call_id = self._nonblank(buffer.call_id)
            name = self._nonblank("".join(buffer.name_parts))
            if (
                buffer.call_type != "function"
                or not buffer.arguments_seen
                or call_id in call_ids
            ):
                raise self._invalid_response()

            call_ids.add(call_id)
            calls.append({
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": "".join(buffer.argument_parts),
                },
            })
        return calls

    def finish(self) -> ChatCompletion:
        if (
            self._finalized
            or self._metadata is None
            or self._finish_reason is None
        ):
            raise self._invalid_response()

        response_id, model, created = self._metadata
        message: dict[str, object] = {
            "role": "assistant",
            "content": "".join(self._text_parts) if self._content_seen else None,
        }
        calls = self._build_tool_calls()
        if calls:
            message["tool_calls"] = calls

        try:
            response = ChatCompletion.model_validate({
                "id": response_id,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [{
                    "index": 0,
                    "finish_reason": self._finish_reason,
                    "message": message,
                }],
                "usage": self._usage.model_dump() if self._usage is not None else None,
            })
        except ValidationError:
            raise self._invalid_response() from None

        self._finalized = True
        return response
