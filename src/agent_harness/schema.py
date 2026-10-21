from typing import Literal, TypedDict

type JSONValue = (
    None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]
)

type JSONObject = dict[str, JSONValue]

class ToolError(TypedDict):
    code: str
    message: str

class ToolSuccess(TypedDict):
    success: Literal[True]
    result: JSONValue

class ToolFailure(TypedDict):
    success: Literal[False]
    error: ToolError

type ToolOutput = JSONObject
type ToolResult = ToolSuccess | ToolFailure

type TerminationReason = Literal[
    "completed",
    "max_steps_exceeded",
    "model_incomplete",
    "tool_budget_exceeded",
    "cancelled",
    "context_limit_exceeded"
]
