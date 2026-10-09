# Minimal Agent Contracts

## Scope

These types describe the initial teaching exercise, independently of any model provider's wire format. That exercise supported one tool call per model response and synchronous tool execution. Its loop is not present in the current source tree. The next exercise uses Chat Completions messages and must handle multiple tool calls per response.

The contracts are implemented in `src/agent_harness/schema.py` using standard-library `TypedDict`, `Literal`, and union types. Type hints do not validate dictionary values at runtime. Add boundary validation when external model responses are introduced.

This project's contract borrows function names, JSON arguments, and call-result correlation from the [OpenAI function-calling guide](https://developers.openai.com/api/docs/guides/function-calling). It is a teaching-oriented internal contract, not a reproduction of Codex or Claude Code internals. A future provider adapter must translate provider-specific wire formats and preserve required provider state.

## Shared Values

`JSONValue` represents `None`, booleans, integers, floats, strings, lists of JSON values, and dictionaries with string keys and JSON values. Exclude non-finite floats when serializing to JSON.

`ToolError` has two required string fields: `code` and `message`. Initially use codes `unknown_tool`, `invalid_arguments`, and `tool_execution_failed`.

## Message Variants

Every message has a required `type` discriminator. Required fields must be present; avoid using optional fields to combine unrelated message variants.

| Python type | Discriminator | Required payload | Produced by |
| --- | --- | --- | --- |
| `UserMessage` | `user` | `content: str` | Host |
| `ToolCall` | `tool_call` | `call_id: str`, `name: str`, `arguments: dict[str, JSONValue]` | Model adapter |
| `ToolSuccess` | `tool_result` | `call_id: str`, `success: Literal[True]`, `result: JSONValue` | Host |
| `ToolFailure` | `tool_result` | `call_id: str`, `success: Literal[False]`, `error: ToolError` | Host |
| `FinalAnswer` | `final` | `answer: str` | Model adapter |

Define these unions:

- `ToolResult = ToolSuccess | ToolFailure`
- `ModelResponse = ToolCall | FinalAnswer`
- `Message = UserMessage | ToolCall | ToolResult | FinalAnswer`

The model proposes tool calls and final answers. The host records user input and actual tool outcomes. A model must not fabricate a host tool-result message.

## Run Result

`RunResult` is returned by the host; it is not a message and is not appended to history.

| Field | Type | Meaning |
| --- | --- | --- |
| `answer` | `str | None` | Final answer, or `None` if no final answer was produced |
| `termination_reason` | `Literal["completed", "max_steps_exceeded"]` | Why the host stopped |
| `model_calls` | `int` | Number of model calls made during this run |
| `messages` | `list[Message]` | Complete ordered history for this run |

Invariants:

- A completed run has a final-answer message as its last message, and `answer` matches that message.
- A step-limited run has `answer=None` and contains no final-answer message.
- An empty string is a valid final answer; use termination reason rather than answer truthiness to determine completion.
- Each model invocation counts as one step. Tool execution does not increment `model_calls`.
- Do not call the model after reaching `max_steps`.
- Tool results copy the request's `call_id`; IDs must be unique among tool calls within a run.
- A tool success contains `result`; a tool failure contains `error`. Zero and `None` can be successful tool results.
- Record the model response before acting on it, including final answers.

## Tool Arguments

`ToolCall.arguments` is a generic transport payload. Each tool has its own argument contract.

`AddArguments` remains from the initial exercise; addition is not a registered tool in the current product. Current tool declarations live beside their handlers in `src/agent_harness/tools/bash.py` and `src/agent_harness/tools/read.py`. Do not infer tool-specific validity from the generic JSON type alone.

## Initial Error Policy

When Task 3 introduces tool error handling, represent expected tool failures as `ToolFailure` messages and let the model respond to them within the remaining step budget. The fake model must inspect `success` before reading `result`. Do not convert arbitrary host programming errors into successful run results.

Runtime validation and error execution are later implementation work; defining their shapes does not mean they are already implemented.

## Successful Example

```json
[
  {"type": "user", "content": "Add 17 and 25 using the add tool."},
  {"type": "tool_call", "call_id": "call_001", "name": "add", "arguments": {"a": 17, "b": 25}},
  {"type": "tool_result", "call_id": "call_001", "success": true, "result": 42},
  {"type": "final", "answer": "42"}
]
```

The successful run has `termination_reason="completed"`, `model_calls=2`, and `answer="42"`. The tool result is numeric; the final answer is user-facing text.
