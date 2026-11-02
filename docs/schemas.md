# Agent Contracts

## Scope and Ownership

The implementation uses OpenAI SDK types for Chat Completions messages and project-owned types for tool-result payloads. The earlier custom message protocol and addition exercise have been removed from `schema.py`.

| Owner | Types | Responsibility |
| --- | --- | --- |
| OpenAI SDK | `ChatCompletionMessageParam`, `ChatCompletionToolMessageParam` | Provider message format |
| `providers/base.py` | `ChatModel`, `AsyncChatModel`, `ModelError` | Synchronous/async generation protocols and normalized provider errors |
| `providers/base.py` | `AsyncStreamingChatModel` | Optional context-managed async chunk stream alongside complete generation |
| `stream_types.py` | `ModelTextDelta`, `ModelTextDeltaHandler`, `StreamAttemptError`, `StreamObserverError` | Provisional presentation and internal failure-origin/progress contracts |
| `providers/errors.py` | `classify_api_error` | Shared safe error classification used by both provider adapters |
| `schema.py` | `JSONValue`, `ToolOutput`, `ToolError`, `ToolSuccess`, `ToolFailure`, `ToolResult` | Serializable outputs and result payloads |
| `tool_registry.py` | `ToolHandler`, `ToolContext`, `ToolDefinition` | Tool execution and registration interfaces |
| `permissions.py` | `ToolPermissionRequest`, `PermissionDecision`, `ToolPermissionPolicy` | Validated action snapshot and caller-owned permission decisions |
| `tool_recovery.py` | `ToolRecoveryPolicy`, `ToolRecoveryState`, `RecoveryDecision` | Optional bounded model-directed repairs and per-run successful-action guards |
| `context.py` | `ContextEstimate`, `ContextEstimator`, `JsonHeuristicEstimator` | Strict input-estimate snapshots, estimator interface, and baseline heuristic |
| `compaction.py` | `CompactionPolicy`, `CompactionResult`, `compact_old_turns` | Whole-turn candidate search and compaction configuration |
| `history_validation.py` | `validate_history_protocol`, `validate_request_history` | Shared completed-history and request-boundary protocol checks |
| `context_preparation.py` | `prepare_context` | Per-step measurement, budget/compaction decision, context events, and cancellation checkpoints; returns a stop reason or None for readiness |
| `run_state.py` | `AgentRun`, `RunState` | Host run outcome and per-run bookkeeping; `AgentRun` remains importable from `agent_loop.py` |
| `session_schema.py` | `SessionPayload`, `SessionRun`, `SessionMessage` | Validated storage envelope and text/function message structures |

These annotations do not validate values at runtime. The dispatcher and individual handlers perform runtime checks.

The loop accepts `ChatModel` instead of the concrete DeepSeek adapter. Implementations need a compatible `generate()` method, not inheritance from the protocol. The interface still uses OpenAI SDK message and response types; it decouples provider implementations without introducing a provider-neutral message format. Offline execution with a fake model has been checked; static protocol conformance has not yet been checked by a type checker. See [Runtime Architecture](architecture.md) for module ownership and execution order after the P4 refactor.

`schema.py` remains independent of execution modules. `ToolOutput` lives there because it is a data-only alias. `ToolHandler` describes a callable interface and belongs with the tool execution context. A future precise callable type may reference `ToolContext`; importing that context into `schema.py` would create a circular dependency because the registry already imports shared types from the schema.

## Shared Values and Tool Results

`JSONValue` represents `None`, booleans, integers, floats, strings, lists of JSON values, and dictionaries with string keys and JSON values. Serialization uses `allow_nan=False` to reject non-finite floats.

`ToolOutput = dict[str, JSONValue]` is the return contract for registered handlers. `ToolHandler = Callable[..., ToolOutput]` specifies the return type. Registered handlers now follow `handler(context, arguments)` with their concrete `ToolArguments` subclass; the broad alias does not statically enforce the model-handler pairing.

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

Tool argument models live beside their handlers in `tools/bash.py`, `tools/read.py`, and `tools/edit.py`. Arguments arrive as a JSON string and must decode to an object. The dispatcher validates that object using the registered argument model before invoking a handler with `(context, validated_arguments)`. Parameter defaults, required fields, and constraints come from the same model that generates the tool JSON Schema. Python signature binding is no longer part of input validation.

Callers supply `tool_registry` to the dispatcher. Discovery of built-in tools happens in the CLI before the run; the loop does not discover tools or access the global registry. The dispatcher uses the shared registry and executes a permitted handler once; denied or invalid calls do not execute it.

## Error Policy

Expected errors become serialized failure payloads so the model can respond to them:

| Code | Condition |
| --- | --- |
| `unknown_tool` | Missing or unregistered tool name |
| `invalid_arguments` | Invalid JSON, non-object arguments, Pydantic parameter validation failure, or expected handler validation failure |
| `tool_timeout` | `subprocess.TimeoutExpired` |
| `file_changed` | `WorkspaceConflictError`: the file differs from the original snapshot |
| `file_not_found` | `FileNotFoundError` during execution |
| `permission_denied` | `PermissionError` during execution |
| `tool_denied` | Caller-supplied permission policy denies a validated action; message is the policy reason |
| `execution_failed` | Other filesystem/OS errors or text decoding errors |

An invalid call ID raises `ValueError` because the host cannot construct a correlated response. Unexpected programming errors propagate instead of being converted into generic tool failures. Current handlers use `ValueError` for validation; the dispatcher therefore classifies handler `ValueError` as `invalid_arguments`. This convention is not a general way to distinguish every programming error from an input error.

## Tool Permission Policy

`run_agent()` and `execute_tool_call()` accept optional `permission_policy: ToolPermissionPolicy | None`. `None` retains the existing library behavior. A supplied callable is checked with `is None`, so a callable with falsey boolean behavior is still invoked. Policy is per run and is not stored in RunLimits, the registry, or session files. The CLI supplies the console policy described below.

`ToolPermissionRequest` is a frozen dataclass containing `call_id`, registered `name`, `arguments: dict[str, JSONValue]`, resolved `workspace: Path`, and optional `cancel_event`. The dispatcher uses a deep copy of `validated_arguments.model_dump(mode="json")`, including defaults. The request dictionary can be mutated by a policy, but those changes do not affect the handler's validated argument object. Frozen fields do not imply a deeply immutable dictionary. No handler reference is exposed to the policy.

`PermissionDecision` is a strict frozen Pydantic model that forbids extra fields and requires boolean `allowed` and a nonblank string `reason`. Both allowed and denied decisions include a reason. Returning any other type raises `TypeError("Permission policy must return PermissionDecision.")`.

The dispatcher validates the call ID/name, parses JSON, resolves the registered tool, and validates arguments before invoking `_permission_feedback()`. Unknown tools, invalid input, and whole-batch budget rejection never reach the policy. With a supplied policy, cancellation is checked before calling it and after validating its result. Cancellation returns correlated `cancelled` tool feedback; an invalid policy result still raises even if cancellation was also requested. Allowed decisions reach the handler; denied decisions return `tool_denied` with `decision.reason` and the original call ID. The model receives that observation and may continue normally.

Policy invocation is outside the handler's exception conversion block. Policy `ValueError`, `PermissionError`, `OSError`, other exceptions, and keyboard interrupts propagate. Only errors from an allowed handler use existing tool execution error codes. The policy is not an event observer, a prompt instruction, or a sandbox.

`tool_calls` counts dispatcher attempts, so denied calls consume one attempt and retain `ToolStartedEvent` / `ToolFinishedEvent(success=False)`. Started means dispatch began, not that a handler executed. Existing cancellation checkpoints finish the run and pair skipped calls after cancellation during policy evaluation. Model-request retries do not re-evaluate prior tool policies or repeat their handlers. Session version 1, lifecycle event fields, and termination reasons are unchanged.

P5a passed 311 offline tests, including 23 permission tests for model strictness/immutability, allow/deny behavior and reasons, independent nested snapshots, falsey callbacks, validation ordering, malformed returns, exception boundaries, cancellation, budgets, mixed batches, per-run isolation, previous-history preservation, and model retries. No provider API requests were made.

## CLI Tool Approval

Both commands accept `--approval-mode {ask,allow,deny}`, defaulting to ask. `run_cli_turn()` constructs a fresh `ConsolePermissionPolicy` per turn. Its decisions use these exact reasons:

| Condition | Allowed | Reason |
| --- | --- | --- |
| Cancellation before policy evaluation or during confirmation | No | `Tool approval cancelled.` |
| Explicit allow mode | Yes | `Allowed by CLI approval mode.` |
| Explicit deny mode | No | `Denied by CLI approval mode.` |
| Ask without both stdin and stderr terminals | No | `Tool approval requires an interactive terminal.` |
| Ask answer stripped and lowercased is y or yes | Yes | `Approved by user.` |
| Any other answer, including blank | No | `Denied by user.` |

Explicit modes never read or display approval input. Noninteractive ask never consumes stdin or opens another terminal. Redirecting stdout alone does not prevent confirmation. Ask displays call ID, registered name, resolved workspace, and complete validated arguments including defaults, using sorted, indented ASCII JSON with nonfinite numbers rejected. Control characters are escaped. The prompt is flushed to stderr and ends with `Allow this tool call? [y/N]: `. No answers are remembered; each call gets one decision without reprompting. This policy applies to read tools too.

`_read_approval_line()` uses POSIX `select.select()` with a 0.1-second timeout and `os.read(fd, 1)`. Cancellation is checked before descriptor access, each wait, and after readiness. Bytes stop at newline and decode as UTF-8 with replacement. Reading single bytes avoids prefetching a following chat line. EOF discards partial input, sets an available cancellation event outside the signal handler, and returns None. A cancelled result uses the runtime's existing cancelled feedback and outcome. First SIGINT is observed through the existing signal-backed event; second SIGINT propagates `KeyboardInterrupt`. Input/descriptor/output errors propagate rather than becoming user denials; main handles supported errors with exit 1 and closes resources. The input implementation targets POSIX terminals.

Cancelled run exits 130. Cancelled chat retains previous completed history/session and returns to input; EOF at that prompt exits 0. Each later turn gets fresh policy and cancellation state. Denials remain normal tool observations and may lead to successful model completion or existing limit outcomes. Approval prompts do not enter lifecycle events, session metadata, or the JSONL trace. Session version 1 and event contracts are unchanged.

P5b passes all 345 offline tests with none skipped. Its 34 added checks cover formatting, modes, refusal without input consumption, answer matching, cancellation races, EOF, errors, real PTY reads and typeahead, SIGINT, trace separation, fresh chat state, session preservation, and no repeated approval during model retries. No provider API requests were made.

## Run Outcome and Loop

`AgentRun` is a dataclass returned by the host, not a message appended to history.

| Field | Type | Intended meaning |
| --- | --- | --- |
| `answer` | `str | None` | Final answer, or `None` when no final answer was produced |
| `termination_reason` | `TerminationReason` | Completion, cancellation, model-step exhaustion, incomplete response, tool/context-budget rejection, tool recovery exhaustion, or tool recovery stop |
| `model_calls` | `int` | Number of model calls made during the run |
| `messages` | `list[ChatCompletionMessageParam]` | Ordered provider-compatible history |
| `tool_calls` | `int` | Dispatcher attempts, including expected failures; defaults to 0 |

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

When the final allowed model response requests tools within the remaining tool budget, the loop still executes and records those calls before returning `max_steps_exceeded`. The stored observations have not yet been interpreted by another model response. The run history is not a resumable session API.


## Lifecycle Events

`event.py` defines immutable dataclasses and `AgentEventHandler = Callable[[AgentEvent], None]`. `run_agent()` accepts an optional `on_event` callback. Every event in one run carries the same generated `run_id`.

| Event | Timing and payload |
| --- | --- |
| `ContextEstimatedEvent` | When accounting is enabled, before a logical model step; upcoming step number, estimated input tokens, method, and optional input budget |
| `ContextCompactedEvent` | After a fitting candidate is committed and before the model request; upcoming step, removed turns, before/after estimates, and the accepted estimate method |
| `ModelRequestEvent` | Before a model request; `step=model_calls + 1`, per-step `attempt` starting at 1 |
| `ModelResponseEvent` | After a successful adapter return; matching run/step/attempt, adapter elapsed time, and per-response token usage |
| `ModelFailedEvent` | After an adapter exception; matching run/step/attempt, adapter elapsed time, safe description, category, retryability, and optional HTTP status |
| `ModelRetryEvent` | Before backoff; run/step, failed attempt, and planned delay in seconds; cancellation may prevent the next request |
| `ToolStartedEvent` | Before dispatch; current step, call ID, and tool name |
| `ToolFinishedEvent` | After the result is appended to history; matching identifiers and result success flag |
| `RunFinishedEvent` | Before a normal return; model-call count and termination reason copied from `AgentRun` |

Expected tool failures emit `ToolFinishedEvent(success=False)`. Unexpected exceptions propagate and do not emit a finished event for the interrupted tool or run. Input validation errors produce no lifecycle events. Callbacks are synchronous; callback exceptions currently propagate and can interrupt execution. The callback is an observation interface, not a permission-control mechanism.

The CLI serializes events with `dataclasses.asdict()` and prints one JSON object per line to stderr. It also prints a plain-text summary or error on stderr. Tool arguments, file contents, and model answers are not included in event payloads. The answer goes to stdout. Offline tests verify event ordering, IDs, success flags, normal exit paths, and integration with a real temporary-file read.


## Workspace File Resolution

`workspace.resolve_workspace_file(context, path)` accepts a nonblank relative path to an existing regular file. It resolves the path with `strict=True`, rejects resolved paths outside the workspace, and returns the resolved `Path`. Missing files raise `FileNotFoundError`. Absolute paths are rejected even when they refer to an internal file. Internal symlinks are accepted; symlinks resolving outside the workspace are rejected. The read tool now uses this shared function; its pagination and output contract are unchanged. Resolution is a path check, not protection against concurrent filesystem changes or unrestricted Bash access.


## Exact-Text Editing

The registered `edit` tool accepts `path`, nonempty `old_text`, and string `new_text`. Empty replacement text deletes the match. Whitespace-only old text is valid. The tool reads UTF-8 with `newline=""`, requires exactly one occurrence including overlapping matches, and builds the replacement from the original prefix and suffix. Missing or ambiguous matches raise `ValueError` without modifying the file.

Its current output is `{"path": "relative/path", "replacements": 1, "changed": true}`. The replacement-count field is `replacements`. Identical old and new text returns `changed=false` and skips writing.

`workspace.write_atomic_text()` writes a temporary file in the target directory, preserves permission bits, and replaces the target with `os.replace()`. It cleans temporary files on success and ordinary failure paths. Encoding or replacement failure before a successful replace leaves the original file intact. It compares the current content to the required `expected_content` snapshot immediately before replacement. Detected conflicts raise `WorkspaceConflictError`, preserve the external update, and become `file_changed` tool feedback. This does not provide power-loss durability, protection against changes between the final check and replacement, preservation of all filesystem metadata, or a filesystem sandbox. A hard process kill can leave a temporary file behind.

Unchanged newline sequences are preserved. Read-tool output normalizes line endings for display, so model-provided multiline old text can fail to match CRLF files; newline compatibility remains future work. Offline tests verify successful editing and agent dispatch. The learner reported a successful live read/edit/read task in a disposable workspace, with an independently checked change from Status: draft. to Status: ready.. This is a smoke check, not a reliability evaluation.


## Final File-Version Check

`ensure_file_unchanged(target, expected_content)` reads UTF-8 with `newline=""` and compares exact text, including original line endings. Mismatch raises `WorkspaceConflictError`, an `OSError` subclass defined in `error.py`, with instructions to reread before editing; read errors propagate. The check itself does not write.

`edit` supplies its original read snapshot to `write_atomic_text`. The writer checks that snapshot after preparing the temporary file and setting permissions, inside its cleanup-protected `try` block and before `os.replace`. Offline tests simulate external changes and deletion at this check, verify replacement is skipped, and verify temporary-file cleanup and dispatcher feedback. A matching snapshot permits the existing write path. This is an optimistic check with a remaining check-to-replace race, not a lock or atomic compare-and-swap operation.


## Recovery Feedback

The dispatcher catches conflict, missing-file, and permission exceptions before the general `OSError` branch. It preserves the tool call ID and original exception message. Tool-specific descriptions and error results carry usage and recovery guidance; global system instructions do not enumerate every file error.

A scripted fake-model test simulates a conflict, checks the `file_changed` feedback, reads the current file, and edits it using the new snapshot while preserving an unrelated external change. With one allowed model call, the same task stops without overwriting the external change. This proves the host feedback and recovery path work; it does not establish that a real model reliably chooses those actions. No automatic edit retry was added.

## Tool Execution Budget

`RunLimits(max_tool_calls=20)` accepts a positive integer; booleans are rejected. The runtime reads this limit from its required `limits` argument. The CLI exposes `--max-tool-calls` with the same default. This budget is separate from `max_steps`. It limits dispatcher attempts, not model requests, wall-clock duration, tokens, or API cost. Expected dispatch failures consume budget.

The host checks the entire requested batch against the remaining budget before dispatch. If the batch is too large, none of its calls execute. Each requested call receives a correlated failure message with code `tool_budget_exceeded`, and the run terminates with the same reason. Rejected calls do not increment `tool_calls` or emit tool-started/tool-finished events. The run-finished event contains both counters. Budget exhaustion alone still allows a model request for a final answer, subject to `max_steps`.

Offline tests verify whole-batch rejection, remaining-budget accounting, expected-error attempts, completion after exact exhaustion, model-step precedence for accepted batches, incomplete responses, and input validation. The CLI passes the configured budget and emits the counter in the final event; its plain-text summary includes both counters. All 85 offline tests pass.

## Runtime Configuration

`run_agent()` requires `system_prompt: str` and `tool_registry: ToolRegistry`. The prompt must be a nonempty, nonblank string and is stored as supplied. The same registry supplies declarations once per run and resolves tool handlers during dispatch. Empty registries are valid; undeclared tool names produce `unknown_tool` feedback and consume an attempt. Independent registries can define the same name with different handlers without cross-run lookup. Callers should keep registrations stable during a run because declarations are captured once while handler lookup uses the supplied registry.

The CLI owns its default repository prompt and discovers trusted built-in modules into the existing global registry. This assembly choice does not impose a global registry on the runtime. The execution context currently requires a workspace, and the model protocol still uses OpenAI SDK types.

## In-Memory Conversation Continuation

`run_agent(previous_run=...)` can continue a completed run by copying its messages and appending the new user input. The system prompt must match the first historical message. Model/tool counters, budgets, and run IDs are per turn. The caller is responsible for keeping the workspace and tool configuration consistent across turns. This is continuation after completion, not recovery of an interrupted run or a disk persistence API.

Offline checks verify retained tool observations, nested-history isolation, counter and event resets, and preservation of the previous history after model exceptions. Empty history, missing system-message content, and inconsistent prompts are rejected with `ValueError` before model requests or lifecycle events. All 85 offline tests pass. Historical messages are otherwise treated as trusted runtime output; full external-history validation is deferred.

## Interactive CLI

The `chat` command reuses one model client and workspace across turns. `/exit` and input EOF end the session; `/reset` clears retained history without reverting tool side effects. Only completed turns update retained history. Counters and budgets remain per turn.

All 94 offline tests pass. Checks cover argument combinations, blank input, commands, unfinished-turn history retention, model errors, interrupts, client cleanup, and real-loop history/reset behavior with a fake model. `EOFError` is caught only while reading input. Interactive mode returns 0 on `/exit` or input EOF even if an earlier turn was unfinished. Model errors handled by `main()` exit with 1; interrupts exit with 130. A learner-reported live smoke check confirmed heading recall without tool calls and removal of earlier file context after reset. The offline tests made no API requests; the live check is not a reliability measurement.

## Session Storage

The version-1 envelope contains `version` and a `run` object with `answer`, `termination_reason`, `model_calls`, `tool_calls`, and `messages`. Only completed runs are eligible. Save validation and serialization occur before writing a same-directory temporary file and replacing the target. Loading should validate the envelope and reconstruct `AgentRun`.

Payload validation, `AgentRun` reconstruction, round trips, Unicode and empty answers, failed serialization, and replacement cleanup pass offline checks. All 103 offline tests pass. Missing-file and invalid-JSON errors propagate. Session storage is accepted; CLI integration remains pending. Message validation checks ordering and function-tool call/result pairing for the current text-only session protocol. Atomic replacement is not a durability guarantee or a concurrent-write conflict check. Workspace and tool configuration remain caller-owned.

## CLI Session Persistence

`--session-file` is accepted by `chat` only. Relative paths use the process working directory, and home-directory expansion occurs in `main()`. Startup loads an existing completed run, checks the current system prompt, and treats only a missing file as a fresh session. Completed turns save automatically; unfinished turns preserve the previous file. Reset removes the configured file and clears in-memory history. Workspace and tool configurations remain caller-owned.

All 110 offline tests pass. Checks verify missing-file startup, save/restart history with the real loop and a fake model, unfinished-turn file preservation, reset deletion, malformed files, prompt mismatch, loading interrupts, and save failure reporting with client cleanup. A learner-reported live cross-process smoke check on 2026-10-12 confirmed recall of ORBIT-7391 after restart and absence of the code after reset and another restart.

## History Protocol Validation

The session validator is being extended to check user/assistant/tool ordering and tool-call pairing. Each batch requires distinct nonblank IDs and exactly one matching result per call; result order may vary. IDs may repeat across completed batches. Tool argument strings are retained without JSON parsing, including invalid arguments that produced failure feedback.

All 117 offline tests pass. State transitions, optional empty call lists, nonblank IDs, result pairing, malformed content, and shared payload-validation integration are verified. History validation runs after container and role checks in payload validation, for both saving and loading. It targets the current text-and-function-tool protocol; arbitrary SDK message variants and tool-result JSON schemas are outside this contract.

## CLI Commands

The interface is `run PROMPT` for one agent turn and `chat` for interactive sessions. Shared options follow the command; both accept a configurable system prompt. `chat` alone accepts a session-file path. One agent turn can still include multiple model calls and tool executions. The old positional-task and interactive-flag forms are removed by this migration.

All 120 offline tests pass. Shared arguments are defined before child parsers are constructed. Command-specific namespace fields are accessed only in the relevant branch. Tests cover shared options, custom system prompts reaching both entries, invalid combinations, existing session restoration, and client cleanup. Evaluation development remains paused. Sessions saved with the earlier repository prompt require the same explicit prompt when restored; the loader does not migrate prompts automatically.

## Tool Selection

`--tools` exposes a per-run subset in both CLI commands. Omission retains all discovered tools; an explicit option with no names selects none. `ToolRegistry.select()` should preserve requested order, reuse handlers, copy declarations through registration, and leave the source registry untouched. Invalid or duplicate names raise `ValueError`.

All 127 offline tests pass. Selection applies the registration decorator to the original handler, returns a new registry, and validates nonblank string names. Tests verify request order, handler identity, nested declaration isolation, and selection reaching both commands. A real-loop fake-model check verifies that requesting an unselected tool yields `unknown_tool` without executing its handler. Selection constrains tool lookup, not the capabilities inside a selected tool such as Bash.

## History Limits

`max_history_turns` and CLI `--max-history-turns` include the newly submitted turn. `None` preserves all history; one retains only the system message before the new input. Larger limits retain the newest complete user-led turns, including all tool batches. Previous results must remain unchanged. Saved results contain the trimmed history. This is turn-count truncation, not token budgeting or summarization.

All 134 offline tests pass. Tests cover fresh conversations, limits of one or several turns, limits exceeding available history, complete tool batches, nested isolation, invalid inputs, previous-run checks, and CLI restoration followed by saving the trimmed history. In-memory previous runs are trusted runtime output; persisted histories pass session validation before continuation.

## RunLimits Configuration

`validation.py` owns the shared `PositiveInteger = Annotated[int, Field(strict=True, gt=0)]` constraint; `config.py` owns the immutable Pydantic `RunLimits` model. Model defaults are `max_steps=10`, `max_tool_calls=20`, and `max_history_turns=None`. Only the history limit allows `None`. Unknown fields and assignments are rejected; defaults are validated.

`run_agent()` and `run_interactive()` require a validated `limits: RunLimits` object. The previous standalone limit keywords have been removed. Internal history preparation still receives the individual history limit. The CLI retains integer text parsing and argparse errors, derives defaults from the model, and constructs the run configuration before workspace/client initialization. Validation errors are handled by the existing `ValueError` path. This change does not alter message, result, event, or session-file schemas.

All 141 offline tests pass, covering strict integer validation, immutable configuration, unknown fields, pre-client validation, and reuse of one configuration across turns, alongside existing budget, history, and persistence behavior. Runtime APIs assume supplied configuration objects were constructed through normal validation.

## Async Runtime Contracts

`async_agent_loop.run_agent_async()` has the same arguments and AgentRun result as run_agent(), with AsyncChatModel. Its generate method is awaited and returns a complete ChatCompletion. AsyncDeepSeekModel uses the async SDK client with SDK retries disabled, exposes aclose and an async context manager, and shares classify_api_error with the synchronous adapter. Runtime invocation never closes an injected model client. Existing limits, event types, usage, history validation, and version-1 sessions are reused. The CLI remains synchronous.

The run uses a caller-supplied threading.Event or creates a new one, copying it into ToolContext without modifying the original. Cooperative cancellation returns a cancelled AgentRun after owned work settles, with correlated feedback for unexecuted tool calls. External Task.cancel sets the signal and propagates CancelledError after cleanup; it produces no normal result, no model_failed for cancellation, and no fabricated run_finished. Normal terminal errors retain their propagation rules.

async_support.await_cancellable accepts a factory for a newly owned coroutine, plus an actual Event. It joins its request/watcher tasks on every exit. If both the request and signal are complete, an already-finished response or error is observed first: returned responses are counted with usage/history before cancellation is handled, and terminal errors still propagate. async_support.run_sync_owned runs blocking work in a shielded worker and joins it on external cancellation after setting its signal. It does not detach a live thread. Repeated cancellation cannot abandon cleanup. A noncooperative synchronous tool can delay cancellation; no hard thread-stop guarantee is made.

async_dispatch reuses synchronous dispatch, argument validation, permission evaluation, and handlers in that worker. Policies must support worker-thread invocation. Tool lifecycle events and synchronous context estimators/observers stay in the event-loop thread and must not block it. Retry attempts await model operations and backoff without reexecuting tools, policies, or context compaction. Histories, counters, default signals, and owned tasks are isolated across runs; cleanup does not cancel global event-loop tasks or close a shared client. Native async tool registration and streaming are not part of P9a. See [Async Runtime and Cancellation Ownership](async-runtime.md).

P9a passes 495 offline tests on 2026-10-26, including 38 async checks and two real Bash cancellation/parent-child reaping tests without watchdog intervention. The same tests pass from the source archive against a freshly installed rebuilt wheel. No real model API or remote CI was run.

## Tool and Instruction Integrations

The application-facing package exports the runtime entry points, configuration,
result, model protocols, and tool-registration types. Sync and async drivers
share RunController state transitions. At run entry, a structural registry
snapshot supplies both declarations and dispatch: later registrations affect
later runs. Definitions retain caller-owned handlers; no handler-state copying
or enterprise authorization is implied. Registration rejects blank metadata and
noncallable handlers. CLI output/session helpers have their own modules, and
python -m agent_harness exposes the same command. See
[Foundation Consolidation](foundation-refactor.md).

I1 additionally accepts tool_recovery_policy on both runtime entry points and
--max-tool-recoveries in the CLI. Tool definitions default retry_safe=False;
trusted caller code may enable it, and read explicitly does. Dispatch records
whether failures precede execution before deciding whether model-directed repair
is safe. A fresh per-run ledger blocks identical validated successful unsafe
actions; capture precedes handler mutation. Recovery exhaustion/stops return
tool_recovery_exhausted/tool_recovery_stopped. Remaining calls receive correlated
tool_recovery_skipped feedback without dispatcher attempts. ToolRecoveryEvent
follows tool_finished and precedes normal run_finished; it contains decision
metadata rather than argument values. Model retries, cancellation, streaming
commit rules, and completed-only session storage remain separate. See
[Bounded Tool Recovery](tool-recovery.md) for the complete opt-in contract.

The later P10 foundation adds native async ToolHandler registration, shared
prepare_tool_call validation/approval, and ToolExecutionError for safe expected
adapter failures. Synchronous dispatch returns async_tool_required rather than
invoking a native handler. Async dispatch awaits it with owned cancellation;
synchronous tools retain the worker bridge. One owned stdio MCP connection
supplies namespaced registry entries, local JSON Schema validation, request
deadlines, bounded feedback, and deterministic closure. It never retries tool
execution. Explicit workspace instruction files and optional async CLI execution
share the existing session/trace contracts. Full details and limits are in
[Tool Integrations and Explicit Instructions](tool-integrations.md).

## Streaming Response Contracts

P9b adds `stream: bool = False` and `on_text_delta: ModelTextDeltaHandler | None = None` to run_agent_async and its async request helper. Streaming requires AsyncStreamingChatModel, whose stream() returns an async context manager yielding SDK chunks. Misconfigured streaming options fail before context/request events. The callback is synchronous in the event-loop thread; it receives frozen run_id/step/attempt/text snapshots and is outside AgentEvent and lifecycle JSONL serialization. No callback is allowed in complete mode.

Each attempt has one StreamAccumulator. It concatenates text and interleaved indexed tool fields without parsing argument JSON, requires consistent metadata and terminal framing, and returns one ChatCompletion only after normal EOF and successful stream exit. Usage may be on the final choice or a later empty-choices trailer; repeated identical statistics count once. Malformed/incomplete streams raise safe invalid_response errors. Valid incomplete finish reasons retain the existing model_incomplete behavior. Partial text/calls never enter RunState or trigger handlers on interruption.

StreamAttemptError carries the original exception and has_payload. Existing retry policy applies only before semantic text/tool payload; after progress the original error propagates without replay, while its failure-event classification is preserved. StreamObserverError bypasses model_failed/retry and rethrows the callback's original exception. OperationCancelled and external CancelledError retain P9a behavior, including cleanup and run isolation. await_cleanup shields/joins SDK response-close work even when cancellation arrives during normal exit. A consumer exception remains primary over a secondary close error; ordinary close errors prevent response commit. Result/session schemas and synchronous APIs are unchanged. P9b passes 551 offline tests including 56 streaming checks, also from the source archive against an independently installed wheel. See [Streamed Responses](streaming.md).

## CLI Packaging and Demonstration Inputs

The installed command `agent-harness` maps directly to `agent_harness.cli:main` and shares the module entry point's arguments and exit codes. Help exits before credential loading/client construction. `examples/prepare_demo.py` only creates fixed input files; it refuses existing destinations with exit code 2 and reports filesystem errors with exit code 1. It does not execute the Agent or emit lifecycle events. Source distributions include the generator and tests through MANIFEST.in; wheels contain the runtime and entry-point metadata. P8 release validation included 457 offline checks; the current 640-test suite also passes in the checkout and from an extracted source archive against an independently installed wheel. Remote CI and live provider demonstrations are separate from this evidence. See [CLI Installation and Demonstrations](cli-release.md).

## Context Accounting and Input Budgets

The Python runtime accepts `context_estimator: ContextEstimator | None`. `RunLimits.max_input_tokens: PositiveInteger | None` defaults to None and supplies an optional per-request input budget. The value is not a cumulative run budget or a provider context-window declaration, and it does not reserve or enforce output tokens. Automatic oldest-turn removal is separately enabled through RunLimits.compaction; semantic summarization is not implemented.

| Input budget | Explicit estimator | Behavior |
| --- | --- | --- |
| None | None | Accounting disabled; no extra context events |
| None | Supplied | Estimate and observe without limit rejection |
| Supplied | None | Use JsonHeuristicEstimator and check the limit |
| Supplied | Supplied | Use the caller's estimator and check the limit |

`ContextEstimate(FrozenModel)` requires `estimated_input_tokens: NonnegativeInteger` and `method: NonblankString`. Both fields are required; coercion, extra fields, and field reassignment are rejected. `ContextEstimator.estimate(*, messages, tools)` must return that model. `estimate_context()` passes independent deep copies of the complete prepared messages and selected tool declarations. A non-model return raises `TypeError("Context estimator must return ContextEstimate.")`; estimator errors propagate. A falsey estimator object remains supplied. Primitive constraints come from validation.py rather than being redefined in context.py.

The baseline serializes a JSON object containing messages and tools, with sorted keys, compact separators, ensure_ascii=False, and nonfinite values rejected. It measures UTF-8 bytes and divides by four, rounding up, using method `json-utf8-div4-v1`. This is an estimator representation, not provider wire serialization. The heuristic is not calibrated to a particular provider/model and is not guaranteed to equal or upper-bound actual token counts. Callers can inject model-specific estimates; a passed local budget check does not guarantee provider acceptance.

Before each logical model step, the loop checks cancellation, obtains an estimate if enabled, checks cancellation again, emits ContextEstimatedEvent, checks callback-requested cancellation, and compares against the input budget. Only a value strictly greater than the budget triggers compaction or returns `context_limit_exceeded`; equality is allowed. Cancellation takes precedence over limit rejection. Cancellation during estimation produces no estimate event; invalid returns and estimator exceptions still propagate rather than being treated as cancellation.

The event uses kind `context_estimated` and includes run_id, upcoming step=`model_calls + 1`, estimated_input_tokens, method, and max_input_tokens (possibly null). It carries no prompt, tool arguments, or observations. Retries within a logical step share one estimate and event. Tool feedback causes a new estimate at the next step; no unused request is measured after the final allowed step. Estimator/estimate-observer failures do not produce model_failed, enter model retries, or send a request. Existing default event order is preserved when accounting is disabled.

Limit rejection returns through RunState.finish with answer=None and a normal run_finished event, preserving current messages, paired tool observations, counters, and provider usage. It emits no model_request for the rejected step and does not repeat or roll back tools. The previous completed run is unchanged. The rejected result cannot be saved or continued as a completed session. AgentRun and session version 1 gain no fields. Estimated tokens never populate provider usage, including missing usage reports.

P7a passed all 416 offline tests with none skipped on 2026-10-21, including 33 context checks. Coverage includes strict snapshots/configuration, deterministic byte measurement, estimator isolation and errors, inclusive budgets, enablement modes, per-step checks, event correlation, retry reuse, cancellation ordering, history trimming, selected tools, completed-session preservation, and JSONL/usage separation. No provider API requests were made.

## Safe Context Compaction

`CompactionPolicy(FrozenModel)` has `mode: Literal["off", "drop_oldest_turns"] = "off"` and `keep_recent_completed_turns: NonnegativeInteger = 1`. RunLimits owns an independent default policy and rejects enabled compaction without max_input_tokens. No separate run_agent compaction parameter is required. Both CLI commands expose `--max-input-tokens` (positive), `--context-compaction`, and `--keep-recent-completed-turns` (nonnegative), assembled into RunLimits before client creation.

`validate_history_protocol(messages, *, mode="completed")` accepts typed SessionMessage values. Completed mode requires a final assistant answer; request mode requires a final user message or a complete tool-result batch with the next assistant response expected. Both require one leading system message, valid role ordering, unique IDs within each pending batch, and matching tool results; result order may differ from call order and IDs may be reused after a batch closes. Unknown modes, empty/system-only histories, and pending tool calls are rejected. Function argument strings are retained without JSON parsing. `validate_request_history(messages)` uses a cached strict TypeAdapter before the protocol check. Session persistence calls the same public protocol validator in completed mode; the old private session helper is removed.

`split_context_turns(*, messages)` validates a request boundary and returns an independent deep-copied system message and groups beginning at each user message. The final group is the current turn, including all its assistant calls and tool results. Provider extra fields are preserved. Compaction removes only complete preceding groups and therefore preserves valid request boundaries.

`compact_old_turns(*, messages, tools, estimator, initial_estimate, max_input_tokens, keep_recent_completed_turns=1, cancel_event=None)` searches local candidates under a configured positive budget. It protects the system message, the entire current turn, and the requested number of most recent completed turns. Starting with the oldest eligible turn, it removes one more whole turn and reestimates each candidate; the first estimate at or below the budget wins. `CompactionResult` is a frozen dataclass containing copied messages, estimate, and removed_turns. Already-fitting input, no eligible turns, or no fitting candidate returns an independent copy of the original history and initial estimate with removed_turns=0. Estimator failures propagate without modifying caller history. Cancellation before or after candidate estimation returns None without committing a candidate.

The loop invokes compaction only after an overflow with the policy enabled. A no-fit result ends with context_limit_exceeded and retains all original messages. A fitting candidate is committed after a cancellation check, then emits ContextCompactedEvent. The event has kind=context_compacted, run_id, step=model_calls+1, removed_turns, estimated_input_tokens_before, estimated_input_tokens_after, and method from the accepted estimate. It contains no message/tool content. Intermediate candidates emit no lifecycle events. Callback exceptions propagate; cancellation from this event retains the already-committed reduced history and prevents the model request. Compression does not execute tools, request permission, increment model/tool counters, or add provider usage. Request retries reuse the committed history and do not repeat estimation or compaction.

AgentRun and version-1 session schemas are unchanged. Completed runs save their reduced history; unfinished turns cannot replace the last completed session. The single-run CLI exits 2 for context rejection and 130 for cancellation. Chat retains the previous completed turn/session after either outcome and continues reading input. Turn-count trimming still precedes measurement and compaction. Protected current messages and tool declarations can alone exceed the budget; compaction cannot guarantee a fit or provider acceptance.

P7b passes 446 offline tests with none skipped on 2026-10-26, including 30 new checks across request validation, splitting, candidate search, runtime events/cancellation/retries, session round trips, and CLI configuration. Existing tests use the new public validator and updated configuration fixtures without compatibility aliases. No provider API requests were made.

## Shared Validation Contracts

`validation.py` is the canonical definition site for `PositiveInteger`, `NonnegativeInteger`, `NonnegativeFiniteSeconds`, `NonemptyString`, and `NonblankString`. Reusable constraints apply the same rules in model fields and cached raw-value adapters. `NonemptyString` permits whitespace; `NonblankString` rejects whitespace-only input and preserves accepted values. Integer constraints reject booleans and coercion. Finite seconds preserve the existing acceptance of integer durations as floats.

`StrictModel` supplies strict fields and forbidden extras. `FrozenModel` adds frozen fields and default validation for run limits, usage snapshots, retry policies, and permission decisions. Tool arguments remain mutable with validated defaults; session message models retain their local extra-provider-field allowance. Feature ranges, cross-field relationships, callback result types, and protocol state checks remain local. `schema.py` adds the shared `JSONObject` alias without changing tool-result serialization. The validation cleanup passes 383 offline tests; generated tool declarations and public model default/output snapshots match the baseline. See [Shared Types and Validation](validation.md) for imports and error behavior.

## Pydantic Session Structure

`session_schema.py` uses strict models for the version-1 envelope, completed-run fields, and nested messages. `SessionMessage` is a discriminated union selected by `role`. Reusable nonblank-string constraints validate system content and function-call IDs without trimming their values. Model calls reuse the positive-integer constraint; tool-call counts allow zero. The version remains an integer equal to 1, with booleans rejected.

The envelope and run models forbid extra fields. Message, function-body, and function-call models preserve extra provider fields, matching the earlier storage behavior. Assistant messages accept omitted/null content only when requesting tools. Model validators enforce the initial system message and final answer consistency. Argument strings remain unparsed so malformed tool arguments with failure feedback can be stored.

`_validate_session_payload()` returns a validated `SessionPayload` and runs the history state machine on its typed messages. `_validate_message_history()` now assumes structurally validated messages and checks only ordering, duplicate batch IDs, and pending-result completion. Its tests validate raw fixtures through a Pydantic `TypeAdapter` first.

Serialization uses `model_dump(exclude_unset=True)` to preserve the difference between absent fields and explicit null/empty values. JSON writing still rejects nonfinite floats and uses the same atomic replacement path. Loading reconstructs the existing `AgentRun` and SDK-shaped dictionaries, so callers and the version-1 file format stay unchanged. Structural failures use `ValidationError` with field locations; protocol failures remain `ValueError`, both handled by the existing CLI error path.

All 148 offline tests pass. Added checks cover strict version/counters, unknown and missing envelope fields, nested error locations, provider extras, optional-field preservation, malformed argument strings, and the continued need for protocol validation.

## Pydantic Tool Arguments

`ToolArguments` in `tool_registry.py` provides strict validation, forbidden extra fields, and validated defaults. Built-in `ReadArguments`, `EditArguments`, and `BashArguments` extend it beside their handlers. Shared constraints live in `validation.py` and are reused by run limits, session messages, and tool inputs. Nonblank strings retain their original bytes; empty edit replacements and whitespace-only old text remain valid.

Registration requires an `arguments_model` subclass. `ToolDefinition.parameters` generates a fresh JSON Schema from that class, and selection reuses the same class and handler. Mutating an exported declaration does not alter subsequent declarations or runtime validation. The old manually maintained parameter dictionaries and keyword-argument handler convention have been replaced.

Dispatch parses JSON, resolves the selected tool, validates once with `arguments_model.model_validate()`, and passes the resulting model to `handler(context, arguments)`. Failed model validation produces `invalid_arguments` without executing the handler. Unknown tool behavior, attempt counting, and execution error codes are unchanged. Tool argument schemas define supported input structure, not permission to operate on a particular path. File containment, existence, exact matching, and concurrent-change checks remain in execution code.

Direct callers construct the concrete model before calling a handler. Handler annotations are not checked against argument models at registration; mismatched handlers and other unexpected programming errors propagate. JSON Schema expresses declarative constraints; the nonblank after-validator remains a runtime check in addition to its minimum-length declaration.

All 158 offline tests pass. Checks cover generated declarations, strict integer and string semantics, defaults, limits, missing/extra fields, no execution on invalid input, validated-model delivery, selection isolation, and Bash command/timeout forwarding. No live provider requests were made for this migration.

## Shared Raw String Validation

`require_nonblank_string(value, name=...)` applies the shared `NonblankString` constraint through a cached `TypeAdapter`. It preserves valid content and reports a named `ValueError` on failure. Run input, system prompt, call IDs, selected tool names, and workspace paths use this helper. CLI parsing converts its failures into argparse errors; invalid dispatch tool names retain correlated `unknown_tool` feedback. Invalid call IDs still raise because a correlated response cannot be constructed.

Interactive blank-line skipping and `/exit` or `/reset` recognition still use `strip()` as control flow. Raw argument JSON needs to be a string but is not required to be nonblank before parsing. Edit matching and replacement use their distinct existing constraints, so whitespace-only old text and empty replacement strings remain valid. All 163 offline tests pass, including raw string types, content preservation, early rejection, and error-code compatibility.

## Validation Audit

Remaining basic boundary checks now reuse Pydantic adapters: CLI positive-integer conversion, tool JSON string/object parsing, and API-key nonblank validation. The JSON parser preserves scalar types and rejects non-object roots without coercion. API-key rejection happens before client construction. Existing correlated `invalid_arguments` and `unknown_tool` feedback is retained.

Remaining conditionals express protocol states, relationships, execution boundaries, registration class requirements, or input control flow. They are intentionally explicit: message ordering, pending tool IDs, system-prompt consistency, budget exhaustion, workspace containment, file conflicts, and CLI commands are not interchangeable primitive constraints. All 167 offline tests pass.

## Cooperative Cancellation

`run_agent(cancel_event=...)` accepts an optional threading event. Cancellation is cooperative: active synchronous calls return before the next checkpoint can observe the signal. Skipped tool requests receive correlated cancelled failure messages without incrementing attempts or emitting tool execution events. Cancellation returns an answerless result through the normal run-finished event path. Completed runs alone remain eligible for continuation and session storage.

Checks are placed before requests, after valid responses, between tool calls, and after each complete batch. Incomplete-response policy retains precedence over response-time cancellation. All 176 offline tests pass. Helper output, mid-batch accounting, pre-start cancellation, callback cancellation, and final-answer cancellation are verified. A pre-cancelled run emits only its final event. Cancellation during the request callback retains the request event but prevents actual dispatch and keeps model_calls at zero. A request callback can set the signal, so cancellation must also be observed immediately before actual model dispatch.

## CLI Signal Bridge

`run_cli_turn()` owns the per-turn SIGINT bridge. It saves the previous handler, creates a fresh `Event` subclass whose `is_set()` also observes a closure flag, and restores the previous handler in `finally`. The first interrupt only sets that boolean; it does not call `Event.set()` or print from the signal handler. The next normal lifecycle callback prints the cancellation notice once, then forwards the event to `print_event()`. The second interrupt raises `KeyboardInterrupt`, handled by the existing main entry point.

Both `run` and `chat` use this wrapper. Cancelled run results exit with 130; chat cancellations continue without saving or replacing the previous completed history. Input acquisition is outside the temporary handler scope. Each turn uses a new cancellation flag and event, so cancellation does not leak into a later turn.

All 185 offline tests pass. Tests cover handler restoration on normal completion, cancellation and exceptions, first/second interrupt behavior, fresh tokens, exit codes, client cleanup, persisted-history preservation, idle input interruption, and actual local `signal.raise_signal(SIGINT)` delivery with a fake model. No real provider requests were made. Learner-provided terminal output on 2026-10-13 confirmed cancelled run completion with one model call, one tool attempt, and exit code 130; chat cancellation followed by a successful recall turn for VEGA-6284; second-interrupt handling during a model request; and idle-input interruption. Only the cancelled run exit code was explicitly printed in that transcript. These are smoke checks, not process-tree cleanup or reliability measurements.


## Bounded Bash Output

`process_output.py` owns `BoundedTextCapture` and `ProcessOutputCollector`. Bash starts unbuffered binary stdout/stderr pipes. A POSIX selector reads at most one 65,536-byte block per ready stream per poll. Each stream independently retains its first `MAX_OUTPUT_CHARS = 20_000` decoded characters, continues draining excess bytes, and sets its truncated flag only when decoded text exceeds the limit. Returning exactly 20,000 characters does not imply truncation. The limit applies after UTF-8 decoding with replacement and universal-newline conversion, including CRLF split across reads. It is a character limit, not a byte limit.

The capture holds only retained fragments and incremental decoder state; temporary decoded blocks are bounded by read size. It never accumulates discarded output. EOF flushes incomplete UTF-8 sequences and pending carriage returns before closing that stream. `finish()` is idempotent; feeding a finished capture raises ValueError. A collector is finished only when both pipes reach EOF. Closing it is idempotent and does not manufacture EOF; draining a closed collector raises RuntimeError. A temporarily nonready read raises BlockingIOError internally and is retried on a later poll; other errors propagate. A running process whose pipes already closed is still waited for without busy polling.

The returned Bash fields remain `exit_code`, `stdout`, `stderr`, `stdout_truncated`, `stderr_truncated`, and `cancelled`. Nonzero command exits remain successful tool observations. Output capture is bounded independently of cumulative bytes produced; this is not a limit on command memory, total Agent memory, or OS pipe buffers. No new tool arguments, events, or session fields are added.

## Bash Process Cancellation

Each run copies ToolContext and supplies its cancellation event. Bash uses a separate POSIX session, checks cancellation before the monotonic deadline, and polls output at intervals of at most 0.1 seconds. Normal completion requires direct-process exit and both output pipes reaching EOF. Cancellation and timeouts send SIGTERM to the process group and drain through the same collector during a one-second grace period before SIGKILL escalation. The direct process is reaped. Normal and cancelled observations include a cancelled boolean and bounded output; total timeouts still map to tool_timeout. Setup/read errors and KeyboardInterrupt trigger cleanup and propagate. If reader-based cleanup fails, a forced SIGKILL/reap fallback preserves the original exception when fallback cleanup succeeds. Pipes and selector close in cleanup paths.

P6 passes 371 offline tests with none skipped on 2026-10-21, adding 26 tests over P5b. The 17 capture/collector tests cover UTF-8 and newline boundaries, EOF flush, independent limits, descriptor closure, temporary readiness races, setup failures, and memory retention. The 11 real-subprocess tests cover large simultaneous output, exact limits, EOF decoding, closed pipes before process exit, continuous-output cancellation/timeouts, parent/child cleanup, ignored-SIGTERM escalation, and an exited leader whose child retains the pipes. Fixture cleanup succeeds without emergency watchdog intervention. Focused tracemalloc checks keep capture allocations below 1 MiB while feeding 64 MiB, and parent Python allocations below 4 MiB while a real command produces 8 MiB per stream; these bounds are fixture-specific and exclude child/OS memory. No provider requests were made. Cleanup does not cover descendants that leave the process group.


## Model Response Tracing

Every successful model.generate return emits a model_response event after incrementing model_calls and before recording or classifying the assistant message. The event shares run_id and step with its model_request. elapsed_seconds measures only generate using perf_counter; callback time is excluded. prompt_tokens, completion_tokens, and total_tokens are copied from provider usage for that response. Missing usage is represented as null, and reported zero values remain zero. Values are not accumulated across requests or turns.

Pre-dispatch cancellation and model exceptions emit no response event. Incomplete responses still emit a response event. Response callbacks may request cancellation; assistant history and correlated pending-tool feedback are preserved, and incomplete-response classification retains precedence. CLI JSON serialization automatically includes the new event. AgentRun and version-1 session storage are unchanged.

All 206 offline tests pass, including usage mapping and immutability, timing boundaries, per-response counters, callback cancellation, exception behavior, incomplete-response priority, and CLI null serialization. No provider API requests were made. Product implementation remains learner-written; tests and documentation are maintained by the mentor.


## Per-Run Usage Aggregation

RunUsage is a strict immutable Pydantic model. Token fields sum only reported provider usage for the current run; reported_calls and missing_calls make coverage explicit. A reported zero counts as available usage, while absent usage increases only missing_calls. Accumulation is independent of event observers and resets on each run rather than inheriting previous-session totals.

Every normal termination path, including pre-start cancellation, returns a usage snapshot. RunFinishedEvent carries that same snapshot. The CLI prints reported token totals and reported-call coverage, converts nested RunUsage to a JSON object for finished events, and displays unavailable for legacy records with usage=None.

Version-1 sessions optionally store usage. Missing or null usage loads as None; new statistics round-trip through the shared model. Present usage must have reported_calls + missing_calls equal to model_calls. Invalid snapshots are rejected before replacing an existing session file.

All 218 offline tests pass, covering strict fields, immutable accumulation, normal and cancelled exits, observer-free statistics, session restart/reset, legacy files, count validation, and CLI serialization. No provider requests were made. Tests and documentation are mentor-maintained; product code remains learner-written.

## JSONL Trace Persistence

`trace.serialize_agent_event(event)` is the shared serialization boundary for stderr and file output. It converts dataclasses and nested RunUsage into JSON with Unicode preserved and nonfinite numbers rejected. `JsonlTraceWriter(path)` checks the final newline of a nonempty existing file, opens UTF-8 append mode, writes one serialized event per line, and flushes after each write. close() is repeatable; storage errors propagate.

CLI `--trace-file` is optional for run and chat. `events_sink` is passed through interactive turns and invoked before stderr event output. The callback is tested against None rather than truthiness. main() owns the writer through ExitStack across the entire command, and its existing finally closes the model. The trace opens before model construction. A resolved trace/session path collision is rejected before either file is opened. Resetting a conversation does not reset its trace.

All 236 offline tests pass. Checks cover append boundaries, immediate visibility, null/usage serialization, Unicode, invalid-number rejection, storage errors, event equality with stderr, restart append, chat reset, falsey callbacks, open failure before model creation, resolved-path conflicts, sink failure with signal restoration, EOF/idle interruption, real local SIGINT cancellation, and model initialization/execution failures. Failed model calls leave a request event without fabricated response or finish events. No model API calls were made. The writer is single-process and does not repair partial records or provide fsync durability.

## Model Failure Events

`ModelFailedEvent` is a frozen dataclass with `run_id`, `step`, `elapsed_seconds`, `category`, `retryable`, `message`, optional `status_code`, `attempt` defaulting to 1, and fixed `kind="model_failed"`. The runtime catches `Exception` only around `model.generate()`, measures the failed call before invoking the observer, and emits a correlated failed event. It retries an eligible failure within the configured budget or propagates the terminal exception. Cancellation before a retry returns the existing cancelled run outcome. A failed attempt does not increment response/usage counters, append a history message, or emit a response event. Exhaustion and terminal model errors do not fabricate run-finished events. Keyboard interrupts and callback failures retain their existing propagation behavior. Successful incomplete responses still follow `model_response` and `model_incomplete`.

`providers/base.py` owns `ModelError` and `ModelErrorCategory`. The adapter maps timeout, connection, rate-limit, server, authentication, permission, invalid-request, invalid-response, and unknown failures to fixed English descriptions. SDK exceptions remain available through exception chaining rather than serialized request/response bodies. Unexpected exceptions from `generate()` produce an unknown event with a fixed safe description and propagate unchanged. `retryable` indicates eligibility for the runtime policy below; SDK retries remain disabled. A retry candidate does not imply that the provider did not process or bill the failed request.

| SDK failure or HTTP status | Category | Retry candidate |
| --- | --- | --- |
| `APITimeoutError` or HTTP 408 | `timeout` | Yes |
| Other `APIConnectionError` | `connection_error` | Yes |
| HTTP 429 | `rate_limit` | Yes |
| HTTP 500-599 | `server_error` | Yes |
| HTTP 401 | `authentication_error` | No |
| HTTP 403 | `permission_denied` | No |
| Other HTTP 400-499, including 409 | `invalid_request` | No |
| `APIResponseValidationError` or empty completion choices | `invalid_response` | No |
| Other SDK API errors or unhandled status codes | `unknown` | No |

Timeout classification precedes connection classification because the SDK timeout exception inherits from its connection exception. Status and response-validation exceptions retain their HTTP status; exceptions without one use `None`. Empty input remains a caller `ValueError`. Only SDK `APIError` instances are normalized by the adapter; other exceptions propagate. Runtime rethrow uses bare `raise` to preserve the original traceback.

CLI `main()` handles `ModelError` through its existing error-output and exit-code-1 path. The existing serializer writes failed events to stderr and optional JSONL traces. Failed chat turns preserve completed session files and close owned resources. P2's request-only failure trace behavior above describes the prior checkpoint.

All 311 offline tests pass. Coverage includes SDK normalization through the adapter's `generate()` entry point, HTTP classification boundaries, fixed descriptions, preserved exception causes and tracebacks, failed-event timing and identifiers, bounded retries without repeated tool execution, unchanged previous history, callback and cancellation boundaries, incomplete responses, immutable serialization, CLI error output and resource cleanup, and completed-session preservation. No model API requests were made. No failure event or trace guarantees delivery if its observer or storage operation itself fails.

## Model Retry Policy

`retry.py` owns strict immutable `RetryPolicy`. `RunLimits.retry` supplies a fresh default policy. `max_retries` is an integer from 0 through 10, defaulting to 0; booleans are rejected. Finite nonnegative `base_delay_seconds` and `max_delay_seconds` default to 0.5 and 8.0, and the maximum must be at least the base. Extra fields are forbidden. The CLI exposes these through `--max-model-retries`, `--retry-base-delay`, and `--retry-max-delay` and validates the policy before creating a model client.

`retry_delay_seconds()` doubles the base for each extra retry and caps the delay. `wait_for_retry()` uses a monotonic deadline and sleeps in slices of at most 0.1 seconds, polling `cancel_event.is_set()` so the CLI's signal-backed flag is observed. It returns false on cancellation and true after the delay, including zero delay, without clearing the event. It does not catch `KeyboardInterrupt`.

`model_call.generate_with_retries()` owns request, failure, and retry events. A step permits at most `max_retries + 1` attempts, numbered from 1. Retry eligibility requires a `ModelError`, `retryable is True`, and remaining budget. Otherwise the current exception is rethrown with bare `raise`, even if the failure callback also requested cancellation. Eligible retries check cancellation after the failed event, during backoff, and before the next request. Callback and waiting errors propagate without being classified as model failures.

The helper returns a response, that attempt's adapter elapsed time, and attempt number on success; it returns `None` on cooperative cancellation. `run_agent()` turns that cancellation into its existing outcome, or increments response counters and usage before emitting the successful response event. Each step resets retry state. Histories and tool declarations are reused within a step, and tool execution stays outside the retry loop. Failed attempts consume neither the logical step budget nor response usage coverage. Session version 1 and `AgentRun` remain unchanged. Model request/response/failure events add a defaulted `attempt=1`; `ModelRetryEvent` carries `run_id`, `step`, the failed `attempt`, `delay_seconds`, and fixed `kind="model_retry"`. This event describes a plan and does not guarantee another dispatch.

Offline checks cover zero-retry initial dispatch, retry exhaustion and last-exception propagation, per-step resets, capped delays, signal-aware cancellation, actual local SIGINT delivery, unchanged retry inputs, exactly-once prior tool execution, response-only usage, and matching stderr/JSONL attempts. The policy does not implement jitter, Retry-After, or cancellation of an active synchronous model call.

## Grounded UI Results

The MLX knowledge path adds application-level validation after the existing
runtime completes. `rag.answer.GroundedAnswer` requires `status` (`answered` or
`insufficient_evidence`), nonblank `answer`, unique `citations`, and
`missing_information`. Answered results require citations and no unresolved gaps;
insufficient results require explicit gaps. Every listed/inline evidence ID must
belong to the current admitted reference set. Invalid output is not published or
saved and does not trigger a retry. This is structural/ID validation, not semantic
entailment. Runtime events still describe the model loop; application validation
can fail after a runtime completed event.

Knowledge session version 1 retains its retrieval snapshots and adds an optional
`structured_answer` per turn. The UI stores the validated object alongside the
readable conversation answer. Structured conversations have a separate storage
scope; ordinary runtime `AgentRun` and CLI session contracts are unchanged. See
[the complete local RAG baseline](rag-baseline-pipeline.md).
