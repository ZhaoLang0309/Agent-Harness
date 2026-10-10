# Agent Contracts

## Scope and Ownership

The implementation uses OpenAI SDK types for Chat Completions messages and project-owned types for tool-result payloads. The earlier custom message protocol and addition exercise have been removed from `schema.py`.

| Owner | Types | Responsibility |
| --- | --- | --- |
| OpenAI SDK | `ChatCompletionMessageParam`, `ChatCompletionToolMessageParam` | Provider message format |
| `providers/base.py` | `ChatModel` | Structural model interface with a `generate()` method |
| `schema.py` | `JSONValue`, `ToolOutput`, `ToolError`, `ToolSuccess`, `ToolFailure`, `ToolResult` | Serializable outputs and result payloads |
| `tool_registry.py` | `ToolHandler`, `ToolContext`, `ToolDefinition` | Tool execution and registration interfaces |
| `agent_loop.py` | `AgentRun` | Host run outcome |

These annotations do not validate values at runtime. The dispatcher and individual handlers perform runtime checks.

The loop accepts `ChatModel` instead of the concrete DeepSeek adapter. Implementations need a compatible `generate()` method, not inheritance from the protocol. The interface still uses OpenAI SDK message and response types; it decouples provider implementations without introducing a provider-neutral message format. Offline execution with a fake model has been checked; static protocol conformance has not yet been checked by a type checker.

`schema.py` remains independent of execution modules. `ToolOutput` lives there because it is a data-only alias. `ToolHandler` describes a callable interface and belongs with the tool execution context. A future precise callable type may reference `ToolContext`; importing that context into `schema.py` would create a circular dependency because the registry already imports shared types from the schema.

## Shared Values and Tool Results

`JSONValue` represents `None`, booleans, integers, floats, strings, lists of JSON values, and dictionaries with string keys and JSON values. Serialization uses `allow_nan=False` to reject non-finite floats.

`ToolOutput = dict[str, JSONValue]` is the return contract for registered handlers. `ToolHandler = Callable[..., ToolOutput]` specifies the return type but leaves parameter signatures to individual handlers.

`ToolResult = ToolSuccess | ToolFailure` is the envelope constructed by the dispatcher:

| Variant | Required fields |
| --- | --- |
| `ToolSuccess` | `success: Literal[True]`, `result: JSONValue` |
| `ToolFailure` | `success: Literal[False]`, `error: ToolError` |
| `ToolError` | `code: str`, `message: str` |

The current schema permits any JSON value in `ToolSuccess.result`; registered handlers currently return dictionaries. A successful envelope means the handler returned an observation. A Bash command with a nonzero exit code still returns a successful envelope containing that exit code, stdout, and stderr.

## Tool Messages

`execute_tool_call()` returns a `ChatCompletionToolMessageParam` with:

- `role="tool"`.
- `tool_call_id` copied from the model's call ID.
- `content` containing a JSON string encoding a `ToolResult`.

The call ID belongs to the outer message and is not repeated in the result payload. For example, the decoded content of a successful Bash call can be:

```json
{
  "success": true,
  "result": {
    "exit_code": 0,
    "stdout": "hello",
    "stderr": "",
    "stdout_truncated": false,
    "stderr_truncated": false
  }
}
```

Tool argument declarations live beside their handlers in `tools/bash.py` and `tools/read.py`. Arguments arrive as a JSON string and must decode to an object. The dispatcher checks missing and unexpected parameters with `inspect.signature().bind()`. This does not validate JSON Schema constraints or Python annotations; handlers check supported types and values.

Tool discovery must happen before dispatch. The dispatcher uses the shared registry and executes a selected handler exactly once.

## Error Policy

Expected errors become serialized failure payloads so the model can respond to them:

| Code | Condition |
| --- | --- |
| `unknown_tool` | Missing or unregistered tool name |
| `invalid_arguments` | Invalid JSON, non-object arguments, argument binding failure, or handler validation failure |
| `tool_timeout` | `subprocess.TimeoutExpired` |
| `execution_failed` | Filesystem/OS errors or text decoding errors |

An invalid call ID raises `ValueError` because the host cannot construct a correlated response. Unexpected programming errors propagate instead of being converted into generic tool failures. Current handlers use `ValueError` for validation; the dispatcher therefore classifies handler `ValueError` as `invalid_arguments`. This convention is not a general way to distinguish every programming error from an input error.

## Run Outcome and Loop

`AgentRun` is a dataclass returned by the host, not a message appended to history.

| Field | Type | Intended meaning |
| --- | --- | --- |
| `answer` | `str | None` | Final answer, or `None` when no final answer was produced |
| `termination_reason` | `Literal["completed", "max_steps_exceeded", "model_incomplete"]` | Why the host stopped |
| `model_calls` | `int` | Number of model calls made during the run |
| `messages` | `list[ChatCompletionMessageParam]` | Ordered provider-compatible history |

`run_agent()` implements a synchronous bounded loop. Offline fake-model checks verify the following behavior:

- Record the assistant message before dispatching its tool calls.
- Append one matching tool message for every call, including expected failures.
- Handle all tool calls in a response before making the next model request.
- Count each model invocation as one step; tool execution does not increment the count.
- Stop without another model request once `max_steps` is reached.
- Return explicit outcomes for completion, exhausted steps, and incomplete model responses.
- Treat an empty final answer as a string rather than relying on its truthiness.

The loop generates tool declarations once per run. A valid tool response has `finish_reason="tool_calls"` and a nonempty call list. A valid final response has `finish_reason="stop"`, no tool calls, and non-`None` content. Other combinations return `model_incomplete` without executing tools or making another model request. The conversion helper supports function tool calls and explicitly rejects other tool types with `ValueError`.

`model_calls` increments after the adapter returns successfully. Adapter exceptions propagate; the loop does not return an `AgentRun` for a failed model request. This counter is not a complete record of failed attempts or billing.

When the final allowed model response requests tools, the loop still executes and records those calls before returning `max_steps_exceeded`. The stored observations have not yet been interpreted by another model response. The run history is not a resumable session API.


## Lifecycle Events

`event.py` defines immutable dataclasses and `AgentEventHandler = Callable[[AgentEvent], None]`. `run_agent()` accepts an optional `on_event` callback. Every event in one run carries the same generated `run_id`.

| Event | Timing and payload |
| --- | --- |
| `ModelRequestEvent` | Before a model request; `step=model_calls + 1` |
| `ToolStartedEvent` | Before dispatch; current step, call ID, and tool name |
| `ToolFinishedEvent` | After the result is appended to history; matching identifiers and result success flag |
| `RunFinishedEvent` | Before a normal return; model-call count and termination reason copied from `AgentRun` |

Expected tool failures emit `ToolFinishedEvent(success=False)`. Unexpected exceptions propagate and do not emit a finished event for the interrupted tool or run. Input validation errors produce no lifecycle events. Callbacks are synchronous; callback exceptions currently propagate and can interrupt execution. The callback is an observation interface, not a permission-control mechanism.

The CLI serializes events with `dataclasses.asdict()` and prints one JSON object per line to stderr. It also prints a plain-text summary or error on stderr. Tool arguments, file contents, and model answers are not included in event payloads. The answer goes to stdout. Offline tests verify event ordering, IDs, success flags, normal exit paths, and integration with a real temporary-file read.


## Workspace File Resolution

`workspace.resolve_workspace_file(context, path)` accepts a nonblank relative path to an existing regular file. It resolves the path with `strict=True`, rejects resolved paths outside the workspace, and returns the resolved `Path`. Missing files raise `FileNotFoundError`. Absolute paths are rejected even when they refer to an internal file. Internal symlinks are accepted; symlinks resolving outside the workspace are rejected. The read tool now uses this shared function; its pagination and output contract are unchanged. Resolution is a path check, not protection against concurrent filesystem changes or unrestricted Bash access.


## Exact-Text Editing

The registered `edit` tool accepts `path`, nonempty `old_text`, and string `new_text`. Empty replacement text deletes the match. Whitespace-only old text is valid. The tool reads UTF-8 with `newline=""`, requires exactly one occurrence including overlapping matches, and builds the replacement from the original prefix and suffix. Missing or ambiguous matches raise `ValueError` without modifying the file.

Its current output is `{"path": "relative/path", "replacement": 1, "changed": true}`. The field name is singular `replacement`. Identical old and new text returns `changed=false` and skips writing.

`workspace.write_atomic_text()` writes a temporary file in the target directory, preserves permission bits, and replaces the target with `os.replace()`. It cleans temporary files on success and ordinary failure paths. Encoding or replacement failure before a successful replace leaves the original file intact. This does not provide power-loss durability, concurrent-change detection, preservation of all filesystem metadata, or a filesystem sandbox. A hard process kill can leave a temporary file behind.

Unchanged newline sequences are preserved. Read-tool output normalizes line endings for display, so model-provided multiline old text can fail to match CRLF files; newline compatibility remains future work. Offline tests verify successful editing and agent dispatch. Live edit verification remains pending.
