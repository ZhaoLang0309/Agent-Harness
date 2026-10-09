from typing import Literal, TypedDict

type JSONValue = (
    None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]
)

class UserMessage(TypedDict):
    type: Literal["user"]
    content: str

class ToolCall(TypedDict):
    type: Literal["tool_call"]
    call_id: str
    name: str
    arguments: dict[str, JSONValue]

class ToolError(TypedDict):
    code: str
    message: str

class ToolSuccess(TypedDict):
    type: Literal["tool_result"]
    call_id: str
    success: Literal[True]
    result: JSONValue

class ToolFailure(TypedDict):
    type: Literal["tool_result"]
    call_id: str
    success: Literal[False]
    error: ToolError

class FinalAnswer(TypedDict):
    type: Literal["final"]
    answer: str

type ToolResult = ToolSuccess | ToolFailure
type ModelResponse = ToolCall | FinalAnswer
type Message = UserMessage | ToolCall | ToolResult | FinalAnswer
type TerminationReason = Literal["completed", "max_steps_exceeded"]

class RunResult(TypedDict):
    answer: str | None
    termination_reason: TerminationReason
    model_calls: int
    messages: list[Message]

class AddArguments(TypedDict):
    a: int
    b: int
