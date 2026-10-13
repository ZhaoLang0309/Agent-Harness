from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_harness.validation import NonblankString, PositiveInteger
from agent_harness.usage import RunUsage


class _StoredModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class _MessageModel(BaseModel):
    # Preserve optional provider fields without expanding the supported protocol.
    model_config = ConfigDict(strict=True, extra="allow")


class FunctionBody(_MessageModel):
    name: str
    arguments: str


class FunctionCall(_MessageModel):
    id: NonblankString
    type: Literal["function"]
    function: FunctionBody


class SystemMessage(_MessageModel):
    role: Literal["system"]
    content: NonblankString


class UserMessage(_MessageModel):
    role: Literal["user"]
    content: str


class AssistantMessage(_MessageModel):
    role: Literal["assistant"]
    content: str | None = None
    tool_calls: list[FunctionCall] | None = None

    @model_validator(mode="after")
    def require_content_for_final_answer(self) -> Self:
        if not self.tool_calls and self.content is None:
            raise ValueError("Assistant content must be a string when no tools are requested.")
        return self


class ToolMessage(_MessageModel):
    role: Literal["tool"]
    tool_call_id: str
    content: str


SessionMessage = Annotated[
    SystemMessage | UserMessage | AssistantMessage | ToolMessage,
    Field(discriminator="role"),
]


class SessionRun(_StoredModel):
    answer: str
    termination_reason: Literal["completed"]
    model_calls: PositiveInteger
    tool_calls: Annotated[int, Field(ge=0)]
    messages: Annotated[list[SessionMessage], Field(min_length=3)]
    usage: RunUsage | None = None

    @model_validator(mode="after")
    def check_history_boundaries(self) -> Self:
        if not isinstance(self.messages[0], SystemMessage):
            raise ValueError("History must begin with a system message.")
        last = self.messages[-1]
        if not isinstance(last, AssistantMessage) or last.tool_calls:
            raise ValueError("History must end with a final assistant answer.")
        if last.content != self.answer:
            raise ValueError("Final assistant content must match the stored answer.")
        if self.usage is not None and self.usage.reported_calls + self.usage.missing_calls != self.model_calls:
            raise ValueError("Usage call counts must match model_calls.")
        return self


class SessionPayload(_StoredModel):
    version: Annotated[int, Field(ge=1, le=1)]
    run: SessionRun
