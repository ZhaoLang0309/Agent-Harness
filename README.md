# Agent Harness

A reusable Python agent runtime with a macOS desktop app, a local browser UI, and a CLI.

Agent Harness is licensed under the [MIT License](LICENSE).

The target is an [enterprise general-purpose Harness](docs/enterprise-harness.md):
Layer 1 integrates runtime, RAG, context, cross-session memory and workflow
capabilities with defaults; Layer 2 adds optional functional/business plugins;
Layer 3 adapts enterprise systems and rules. Layer 1 is the highest priority.
This is product direction, not a claim that the current runtime implements the
complete core. The [internal service assistant](docs/enterprise-service-assistant.md)
is a reference application. See the [learning plan](tasks/plan.md) and
[task checklist](tasks/todo.md) for review gates and preserved completion history.

The accepted delivery route is **UI baseline first, enterprise enhancements second**.
The local browser UI now reuses the Python runtime for bounded tool tasks,
confirmation, cancellation and saved completed conversations. See the
[UI guide and scope](docs/ui-agent-baseline.md). An opt-in local RAG baseline now
adds local retrieval, per-run evidence and inspectable citations. The
[complete MLX baseline](docs/rag-baseline-pipeline.md) combines Chroma, BM25/dense
retrieval, reranking and validated grounded output on Apple Silicon. Advanced
context, memory and workflows remain deferred.

For the full Chinese planning outline, start with [全局规划大纲](docs/roadmap.zh-CN.md).
For current foundation changes and their limits, see [Foundation Consolidation](docs/foundation-refactor.md).
For supported deployments, data boundaries and pilot acceptance, see
[Production readiness](docs/production-readiness.md). For development and review,
see the [contribution guide](CONTRIBUTING.md).

Applications can import run_agent, run_agent_async, RunLimits, AgentRun,
ToolArguments, ToolContext, ToolRegistry, and ToolRecoveryPolicy from
agent_harness. The two drivers share one runtime controller and take a structural
tool-registry snapshot for each run. Importing the package creates no model clients.
`python -m agent_harness` also exposes the installed CLI.

## macOS Desktop App

Open **Agent Harness** from Applications after installing the macOS package.
The first launch opens model setup in the app if a credential is needed. Enter
your DeepSeek API key and select **Save and start chatting**. The first model
request happens when you send a message. Use **File → Use Workspace Folder…**
to choose the folder used on the next launch. The initial workspace is
`~/Agent Harness Workspace`. The app owns its local service and stops it on quit.

The installer candidate targets Apple Silicon on macOS 26 or later. See the
[macOS desktop build and distribution notes](docs/cli-release.md#apple-silicon-desktop-installer-candidate).

## Local Browser UI

From a checkout, install the optional UI dependencies once with
`uv sync --locked --extra ui`. Then start the local browser Agent:

```bash
.venv/bin/agent-harness-ui
```

Open the exact local URL printed at startup, including its server access token.
On first use, enter your DeepSeek API key in the browser and select **Save and
start chatting**. An existing environment, workspace `.env`, or previously
saved browser credential takes you directly to chat. The first provider
request happens when you send a message. The service binds to `127.0.0.1`;
stop it with Ctrl+C. To try scripted tool approval or cancellation offline,
add `--demo` and send `read README.md` or `wait`. See the
[UI guide](docs/ui-agent-baseline.md#start-and-configure) for setup and storage.

## Development Dashboard

The [read-only engineering showcase](docs/development-dashboard.md) presents
the versioned architecture, module decisions, parameters, preset walkthroughs
and recorded evaluation evidence. It does not execute the Agent:

```bash
uv run --locked --extra ui agent-harness-dashboard
```

The selected Git commit identifies delivered content. The default snapshot now
targets `c0c1325`, including the implemented RAG and dashboard modules. Planned
capabilities remain separate; recorded evaluation dates and limits are retained.

## Local Knowledge Answers

In the browser UI, open **Knowledge base** and import a UTF-8 `.txt` or
`.md` file up to 256 KiB. Once it is ready, ask a question and click the
citation to see the original lines in the conversation. The application
uses keyword search when the local hybrid resources are unavailable.
See [browser document import](docs/ui-agent-baseline.md#import-a-local-document).

For the curated GDUT knowledge example on Apple Silicon, use the developer
commands below. Preparation fetches and verifies the local models.

```bash
brew install llama.cpp
uv sync --locked --extra ui --extra rag --extra rag-mlx
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_gdut.py --output .local-knowledge/gdut
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_mlx.py
uv run --locked --extra ui --extra rag --extra rag-mlx agent-harness-ui --demo --knowledge .local-knowledge/gdut/manifest.json --rag-models .local-knowledge/models/mlx
```

Preparation refuses to overwrite an existing output directory. Keep that directory
for repeatable checks, or choose a new directory to capture another version.
Original pages remain in the Git-ignored local directory and are not redistributed.
Knowledge conversations expose one read-only lookup tool. Choose **Auto** to
let the Agent decide whether to search, **Require evidence** to require valid
citations for factual answers, or **Search again** to require a fresh lookup.
Follow-ups can reuse relevant evidence from the same conversation after a
revision check. Use **Publish local knowledge** to activate a validated update.
The offline demo previews retrieved text. Omitting `--demo` uses the configured
live provider and makes real API requests.
See [RAG baseline, settings and evidence limits](docs/rag-local-baseline.md).

See [setup, publication and answer behavior](docs/rag-baseline-pipeline.md).

The [R2a diagnosis](docs/rag-local-baseline.md#r2a-retrieval-diagnosis-before-an-upgrade)
adds 15 development queries and per-stage recall/ranking/budget attribution.
It uses existing local snapshots and makes no model or network requests;
R2b's frozen local BGE-M3/BM25 comparison is complete. Verified identical weights
were downloaded from the pinned BAAI ModelScope repository. BGE improves
English-to-Chinese complete evidence admission from 4/10 to 10/10, with CPU FP32
p95 55.54 ms and peak RSS 2.01 GiB. P02 and case-sensitive identifiers still fail;
the standalone experiment retained BM25. See the
[execution results](docs/rag-local-baseline.md#r2b-execution-results--complete).

The optional experiment uses the same sources and never contacts a model API:

```bash
uv sync --locked --extra ui --extra rag --extra rag-dense
uv run --locked --extra ui --extra rag --extra rag-dense python examples/compare_bge_m3.py .local-knowledge/gdut/manifest.json --validate-only
```

Actual comparison additionally requires the audited downloader's local artifact.
The runner refuses an existing output directory, preserves failures, and keeps
the 4 GiB / 500 ms gates. Missing weights are an explicit incomplete run, not an
automatic provider fallback or permission to change the model.

## Run

Requires Python 3.13 or newer and uv.

```bash
uv sync --locked
uv run --locked agent-harness --help
```

Set `DEEPSEEK_API_KEY` in your environment or a local `.env` file. Optionally set `DEEPSEEK_MODEL`. Local environment files are excluded from Git.

The installed `agent-harness` command uses the same CLI as `python -m agent_harness.cli`. Help needs no credentials. See [CLI Installation and Demonstrations](docs/cli-release.md) for wheel installation outside the checkout, two reproducible task inputs, expected artifacts, and offline CI. The implementation currently relies on POSIX process/terminal APIs; native Windows support has not been established.

Run the connection example from the repository root. This makes a real API request:

```bash
uv run python -m agent_harness.providers.deepseek
```

Inspect tool discovery without making an API request:

```bash
uv run python -c 'from agent_harness.tool_registry import discover_tools, registry; discover_tools(); print([tool["function"]["name"] for tool in registry.api_tools()])'
```

Tool discovery returns `bash`, `edit`, and `read`. The project uses an installable `src/agent_harness/` package with consistent `agent_harness.*` imports.

Run a repository-inspection task from the repository root. This makes real API requests and executes local tools:

```bash
uv run python -m agent_harness.cli run "Use read to inspect README.md. Report its first heading and cite the file path. Only inspect files; do not modify them." --max-steps 4
```

Use `--workspace PATH` to select a directory. `--approval-mode ask` is the default: every valid tool call requires confirmation on stdin, with its full request displayed on stderr. Both streams must be terminals; redirected stdout is supported. Noninteractive ask refuses tool execution without consuming input. Select `--approval-mode allow` for explicitly authorized unattended execution or `--approval-mode deny` to refuse all valid tool calls. Only `y` or `yes` (case-insensitive, surrounding whitespace ignored) approves; other lines deny once. These choices apply to both run and chat.

`--max-steps` limits model calls (default 10); `--max-tool-calls` limits dispatcher attempts (default 20), including expected failures and denials. An oversized tool batch is rejected in full with `tool_budget_exceeded`. CLI exit codes are 0 for completion, 1 for a handled runtime error, 2 for invalid arguments or an unfinished run, and 130 for interruption. Answers go to stdout; lifecycle events, approval prompts, run status, and errors go to stderr. Each lifecycle event is a JSON object on its own line, correlated by `run_id`; tool events also contain `call_id`. Stderr includes plain text and is not exclusively JSON Lines. `--trace-file` records only lifecycle events.

## Current Status

- DeepSeek Chat Completions adapter with thinking disabled.
- Decorator-based tool registration and trusted local module discovery.
- Local `bash`, paginated `read`, and exact-text `edit` tools.
- Shared workspace-file validation and atomic UTF-8 editing with preserved newline bytes and permission bits.
- Shared JSON value and tool-result payload types.
- Tool-call dispatcher with JSON parsing, strict parameter models, and expected-error feedback.
- Caller-supplied per-run tool permission policy, evaluated after validation and before handler execution.
- Bounded Bash output capture while continuously draining stdout and stderr.
- Injectable context estimates and optional input-budget checks before each model step.
- Optional oldest-completed-turn compaction with protected current and recent turns, configurable from the CLI.
- An async Python runtime with cancellable model requests, owned tool workers, and per-run cancellation isolation.
- Optional streamed text/tool assembly with provisional text callbacks and tool dispatch only after stream completion.

The synchronous and async Python runtimes support bounded model/tool execution, configurable prompts and registries, session continuation, cancellation, usage tracing, opt-in model retries, tool permission callbacks, and optional context input budgets and compaction. The async API also supports streamed responses. The CLI defaults to synchronous execution and also exposes async/stream execution, MCP tools, explicit instructions, and console confirmation. Tool dispatch, request attempts, history preparation, and run bookkeeping have separate modules; see [Runtime Architecture](docs/architecture.md) for a reading order. At the F1 foundation checkpoint, 640 offline tests passed, covering protocol ordering, error feedback, workspace boundaries, exact edits, retry budgets, cancellation, resource cleanup, bounded output, permissions, terminal confirmation, shared validation, context accounting/compaction, session compatibility, reproducible release workflows, async ownership, and streaming safety.

Those F1 tests also passed from an extracted source distribution against its independently installed wheel. Source packaging includes the demonstration generator and supporting files through MANIFEST.in. The GitHub Actions workflow is configured for offline verification; remote CI execution and live async provider demonstrations have not been run in this acceptance check.

Learner-reported live smoke checks include README inspection, a read/edit/read task in a disposable workspace, conversational recall/reset, session restart, and CLI interruption. These demonstrations do not establish task success rates, real-model recovery reliability, or production isolation. Evaluation remains paused. The earlier arithmetic exercise is not part of the current source tree.

The Bash tool executes local commands. A working directory is not a sandbox. Bash cancellation and timeouts terminate its POSIX process group. Runtime callers can supply a permission policy; the CLI supplies a fresh console policy each turn. Interactive approval and output collection use POSIX descriptor polling. Bash retains at most 20,000 decoded characters per stream while draining excess output. Stronger execution isolation remains future work.

The UI delivery checkpoints add 18 offline tests (658 total, no skips), passing
both in the checkout and against the source-rebuilt wheel in an independent
environment. Local Chrome checks cover approval, denial, cancellation, refresh,
conversation switching and responsive layout. Message presentation also checks
Markdown/code, safe content, collapsed tools, copy, provisional/final deduplication
and scroll preservation. This is offline UI/runtime evidence,
not live-provider effectiveness or a capacity measurement.

## Async Python Runtime

For async callers, `await run_agent_async(...)` accepts AsyncChatModel and the same RunLimits, ToolContext, registry, history, and observer contracts. `AsyncDeepSeekModel` provides an async adapter whose client is closed by its creator. Cooperative threading.Event cancellation returns a cancelled result; external Task.cancel propagates CancelledError after owned work settles. Existing synchronous tools run in a worker, and cancellation waits for that worker rather than abandoning it. See [Async Runtime and Cancellation Ownership](docs/async-runtime.md) for API usage, callback/thread boundaries, and limitations.

Set `stream=True` and optionally `on_text_delta=handler` for incremental text. The handler receives frozen ModelTextDelta values with run_id, step, attempt, and text. Text is provisional: the runtime commits a response and permits tools only after normal stream termination, complete assembly, and response closure. Failures after text/tool payload are not automatically replayed; callback failures propagate without model retry. Text deltas are separate from lifecycle JSONL events. See [Streamed Responses](docs/streaming.md) for the full contract and usage example.

The CLI accepts `--async`, `--stream`, `--mcp-config PATH`, and repeated `--instruction-file PATH`. Streaming and MCP imply async mode; the default remains synchronous. Native async tools share the existing registry, argument validation, approval, and feedback path. One explicitly configured local stdio MCP server can supply namespaced tools. Instruction files load explicitly from inside the workspace, with bounded UTF-8 input and declared precedence. See [Tool Integrations and Explicit Instructions](docs/tool-integrations.md) for config, lifecycle limits, and an offline MCP example requiring no model key.

## Tool Permission Policy

Optional bounded tool recovery is available through
`tool_recovery_policy=ToolRecoveryPolicy(max_recoveries=2)` or CLI
`--max-tool-recoveries 2`. It distinguishes validation failures from execution
failures, stops on denial or uncertain side effects, and blocks identical
successful non-retry-safe actions within one run. No tool is automatically
retried. Run `uv run --locked python examples/recovery_drill.py --scenario uncertain`
for a scripted offline demonstration requiring no API key. See
[Bounded Tool Recovery](docs/tool-recovery.md) for all seven scenarios and limits.

Python callers may pass `permission_policy` to `run_agent()` or `execute_tool_call()`. The synchronous callable receives a `ToolPermissionRequest` containing the call ID, registered name, workspace, cancellation event, and an independent JSON snapshot of validated arguments with defaults. It returns an immutable `PermissionDecision(allowed=..., reason=...)`. Omission preserves existing library execution behavior. CLI defaults separately require confirmation through `ConsolePermissionPolicy`.

During confirmation, EOF or the first Ctrl+C cancels the turn before handler execution. A cancelled run exits 130; chat retains its previous completed history and returns to its input prompt. Persistent EOF at that prompt exits chat with 0. A second Ctrl+C raises the existing interrupt path. Confirmation I/O errors propagate to the CLI error handler (exit 1). Approval is per call and is never remembered.

A denial skips the handler and returns correlated `tool_denied` feedback containing the policy's reason. It consumes one dispatcher attempt and emits a failed tool-finished event, then the model can continue. Whole-batch budget rejection happens before any policy call. Unknown tools and invalid arguments do not reach the policy. Policy exceptions and invalid return types propagate rather than becoming tool execution errors. Cancellation is checked before and after a supplied policy; OS permission errors from an allowed handler retain the separate `permission_denied` code. See [Tool Permission Policy](docs/schemas.md#tool-permission-policy) for the contract.

## Test

Run the offline tests without API requests:

```bash
uv run --locked --extra ui --extra rag python -m unittest discover -s tests -v
```

## Read

- `src/agent_harness/validation.py`: shared field constraints, strict/frozen model policies, and raw boundary validators.
- `src/agent_harness/context.py`: context estimate snapshots, injectable estimators, and input-budget comparison.
- `src/agent_harness/context_serialization.py`: deterministic UTF-8 JSON sizing for the baseline estimate.
- `src/agent_harness/compaction.py`: compaction policy and candidate search over whole completed turns.
- `src/agent_harness/context_preparation.py`: per-step estimation, budget/compaction decisions, cancellation checkpoints, and context events.
- `src/agent_harness/history_validation.py`: shared completed-session and model-request protocol validation.
- `src/agent_harness/config.py`: strict, immutable run limits with reusable positive-integer constraints.
- `src/agent_harness/schema.py`: JSON values and success/failure payloads.
- `src/agent_harness/agent_loop.py`: the bounded host loop and model/tool orchestration.
- `src/agent_harness/run_state.py`: run outcomes, per-run bookkeeping, and shared finish/cancel paths.
- `src/agent_harness/model_call.py`: model attempt events, retries, and adapter timing.
- `src/agent_harness/dispatch.py`: tool-call validation, execution, and correlated feedback.
- `src/agent_harness/permissions.py`: permission request, immutable decision, and policy callback contract.
- `src/agent_harness/cli_permission.py`: console approval modes, safe request formatting, and cancellable POSIX input.
- `src/agent_harness/process_output.py`: bounded incremental text capture and simultaneous stdout/stderr pipe draining.
- `src/agent_harness/history.py`: copied conversation context and assistant-message conversion.
- `src/agent_harness/cli.py`: command execution, JSON event display, interrupts, and resource lifecycle.
- `src/agent_harness/cli_args.py`: command-line argument parsing and defaults.
- `src/agent_harness/session_schema.py`: strict session envelopes and discriminated message models.
- `src/agent_harness/event.py`: immutable lifecycle events and callback contract.
- `src/agent_harness/providers/deepseek.py`: model transport and connection example.
- `src/agent_harness/providers/base.py`: structural model interface using SDK message types.
- `src/agent_harness/tool_registry.py`: tool metadata, execution context, and discovery.
- `src/agent_harness/workspace.py`: shared existing-file validation and atomic text writing.
- `src/agent_harness/tools/`: built-in Bash, file-reading, and exact-text editing tools.
- `docs/schemas.md`: contract semantics and public reference.
- `docs/architecture.md`: module responsibilities, runtime flow, and a VS Code reading order.
- `docs/validation.md`: reusable types, model policies, raw validators, and import guidance for new features.
- `tasks/plan.md`: product and learning roadmap.
- `tasks/todo.md`: current exercises and checkpoints.

The mentor provides complete reference files for the learner to transcribe and directly writes and runs tests. The learner independently implements core agent behavior. Conversations use Chinese; code, comments, and documentation use English. File edits require an explicit request, and subsequent commits are made manually by the learner.

The runtime can execute tasks with independent tool registries and custom system prompts. The current CLI provides a repository-oriented configuration. Workspace-based execution context and OpenAI SDK messages remain part of the current interface. General evaluation infrastructure is planned; a dedicated read-task evaluation module is deferred.

Completed runs can be continued in memory through `previous_run`. Each turn deep-copies the prior history and uses fresh counters, budgets, and lifecycle IDs. The CLI supports interactive in-memory sessions. The session module saves and loads completed runs, and the interactive CLI supports automatic persistence.

## Interactive Sessions

Start an interactive session without a positional task:

```bash
uv run python -m agent_harness.cli chat --max-steps 4 --max-tool-calls 6
```

Enter a task at `You> `. Each ordinary task can make real API requests and execute tools. Blank input is skipped. `/reset` clears conversation history; `/exit` or input EOF ends the session. A reset does not revert file changes. Only completed turns become the history for the next turn; unfinished turns may still have tool side effects. Model and tool budgets reset for each turn. The model client is reused and closed when the session ends. Offline tests verify the interactive behavior. A learner-reported live smoke check confirmed that the second turn recalled the README heading without tool calls and that `/reset` removed the earlier file context. This is one smoke check, not a reliability measurement.

`src/agent_harness/session.py` provides version-1 JSON storage for completed runs. Saving validates and serializes before atomic replacement; loading reconstructs `AgentRun` for continuation. Save and load validate the storage structure, message ordering, and function-tool call/result pairing. The current session format supports text messages and function tools.

To restore and automatically save an interactive session:

```bash
uv run python -m agent_harness.cli chat --session-file /tmp/agent-harness-session.json
```

An absent file starts a new session. Completed turns replace the file; unfinished turns leave it unchanged. `/reset` deletes the configured file and clears retained history. Invalid files or mismatched system prompts fail before task input. Session paths are relative to the CLI process directory, not the workspace; parent directories must exist. Keep the workspace and tool configuration consistent when restoring. Offline restart tests pass; a learner-reported live check confirmed code recall after restart and loss of that context after reset and another restart.

The CLI requires a subcommand: `run PROMPT` executes one agent turn and exits; `chat` starts an interactive conversation. Shared options follow the subcommand. Both support `--system-prompt`; only `chat` accepts `--session-file`. The earlier positional-task and `--interactive` forms have been replaced. Restore a session with the same system prompt used to save it.

```bash
uv run python -m agent_harness.cli run "Explain gradient descent." --system-prompt "You are a concise machine learning tutor."
```

A learner-reported live run/chat smoke check confirmed custom-prompt answering, read dispatch, conversation reset, persisted-session restart, and invalid-argument rejection. These demonstrations do not establish a measured success rate.

## Tool Selection

Both commands accept `--tools NAME ...`. Omit it to expose all discovered tools, supply names to select a subset, or supply the option without names to expose no tools. For `run`, place the positional prompt before this option.

```bash
uv run python -m agent_harness.cli run "Inspect README.md and report its first heading." --tools read
uv run python -m agent_harness.cli run "Explain gradient descent." --tools
uv run python -m agent_harness.cli chat --tools read edit
```

Invalid and duplicate names fail before agent execution. Selection uses a separate registry for both declarations and dispatch. This limits tool entry points; an exposed Bash tool still executes local commands.

## History Limits

Limit retained conversation turns, counting the new turn:

```bash
uv run python -m agent_harness.cli chat --max-history-turns 3
```

This retains at most two completed turns before each new input. Tool requests and their results remain together; the system message is retained once. Omit the option to retain all history, or use 1 to retain only the system message before each new input. Saved sessions contain the trimmed history. This discards old context without summarization and does not enforce a token budget.

## Python Runtime Configuration

The Python entry points `run_agent()` and `run_interactive()` require a `limits=RunLimits(...)` argument instead of separate limit keywords. `RunLimits()` supplies the defaults. Strict validation rejects coercion, nonpositive execution/input limits, negative compaction retention, and unknown fields. The CLI constructs one limits object before creating a model client and reuses it across interactive turns. Session version 1 is retained. Both CLI commands expose input budgets and optional compaction.

```python
from agent_harness.config import RunLimits

limits = RunLimits(max_steps=4, max_tool_calls=6, max_history_turns=3)
```

Session structure is validated by Pydantic models in `session_schema.py`. The separate state machine checks ordering and tool-result pairing. Save/load preserve version-1 JSON, optional message fields, and provider extras through `exclude_unset=True`. Envelope and run objects reject unknown fields. CLI commands and session paths are unchanged.

Tool parameter models live beside their handlers. Registration takes `arguments_model=...` and derives JSON Schema from it; dispatch validates raw arguments before calling `handler(context, arguments)`. Direct Python calls likewise supply a validated model, for example `read(context, ReadArguments(path="README.md"))`. CLI commands and tool-result payloads are unchanged. Filesystem checks and edit conflict detection remain execution responsibilities.

Raw prompt, call-ID, tool-name, and workspace-path boundaries reuse the same nonblank-string constraint through a cached Pydantic `TypeAdapter`. Values are validated without stripping their content. Interactive blank-line skipping and command recognition remain input-control behavior.

The Python runtime accepts `cancel_event: threading.Event | None` for cooperative cancellation. It returns `cancelled`, preserves executed observations, and records matching failure feedback for skipped tools. Each run passes its event to a separate `ToolContext` without changing the caller's context. Bash observes this event while waiting; synchronous model calls and tools that do not observe it still finish before runtime checkpoints handle cancellation. The CLI bridges Ctrl+C to cooperative cancellation during each turn and restores the previous handler afterward.

## Context Input Budgets

Python callers can set `RunLimits(max_input_tokens=8000)` to check an estimated input budget before every logical model step. The runtime measures the actual prepared history after turn trimming and includes selected tool declarations. Tool results are remeasured before the next request; retries within the same step share one estimate. An estimate equal to the budget is allowed; a larger estimate returns `context_limit_exceeded` without sending that request. Current observations and counters are retained, and the previous completed session remains unchanged.

`run_agent(context_estimator=...)` accepts an object implementing `estimate(*, messages, tools) -> ContextEstimate`. The snapshot requires `estimated_input_tokens` and `method`, using the shared strict/frozen validation policy. Estimators receive deep-copied inputs; invalid returns and estimator errors propagate before model dispatch. An explicit estimator without a budget enables observation only. With neither estimator nor budget, accounting is disabled and existing event order is retained.

When a budget is supplied without an estimator, `JsonHeuristicEstimator` measures a deterministic UTF-8 JSON representation and divides its byte size by four, rounding up. Its method is `json-utf8-div4-v1`. This is approximate, may undercount, and does not guarantee provider acceptance. Callers can inject model-specific estimators. The input budget does not reserve output tokens or represent a provider's full context window.

The `context_estimated` event reports the upcoming request step, estimate, method, and optional budget. It contains no prompt or tool contents. Cancellation is checked before/after estimation and after the event callback; cancellation takes precedence over limit rejection. Estimated tokens never fill or accumulate provider usage. See [Context Accounting](docs/schemas.md#context-accounting-and-input-budgets) for the full contract.

Both commands accept `--max-input-tokens N`, `--context-compaction off|drop_oldest_turns`, and `--keep-recent-completed-turns N`. The defaults are no budget, compaction off, and one protected completed turn. Enabling compaction requires a positive budget; retention allows zero. For example:

```bash
uv run python -m agent_harness.cli chat --max-input-tokens 8000 --context-compaction drop_oldest_turns --keep-recent-completed-turns 1
```

Python callers configure the same behavior with `RunLimits(max_input_tokens=8000, compaction=CompactionPolicy(mode="drop_oldest_turns", keep_recent_completed_turns=1))`, importing `CompactionPolicy` from `agent_harness.compaction`.

On overflow, compaction removes one oldest eligible completed turn at a time and reestimates until the first candidate fits. The system message, the entire current turn including tool exchanges, and the configured recent completed turns remain intact. Zero retention still protects the current turn. If none fits, the original history is retained and the turn ends with `context_limit_exceeded`. This discards old information without summarization; it cannot shrink the protected current turn or tool declarations. Completed sessions store the reduced history. Unfinished chat turns preserve the prior completed session and return to the prompt; a single-run context rejection exits with 2.

A successful commit emits `context_compacted` with the upcoming step, removed-turn count, before/after estimates, and estimator method. Candidate estimates emit no extra lifecycle events. Cancellation during candidate search preserves the original history; cancellation from the committed event preserves the reduced history and sends no model request. Retries reuse the committed history without repeating compaction.

## CLI Cancellation

During `run` or an active `chat` turn, the first Ctrl+C requests cooperative cancellation; the current synchronous call can return before the request is observed. The notice prints at the next lifecycle event. A second Ctrl+C raises `KeyboardInterrupt`. Cancelled `run` commands exit with 130. Cancelled chat turns retain the previous completed history and return to input without overwriting the session file. Ctrl+C while waiting for input exits the CLI with 130.

Each turn creates a fresh signal-compatible event. The signal handler updates only a boolean flag; notification output happens in the event observer. Signal handlers are installed on the CLI main thread and restored after completion, cancellation, or exceptions. Offline checks include actual local SIGINT delivery with a fake model; Learner-provided terminal output on 2026-10-13 confirmed cancelled run completion with one model call, one tool attempt, and exit code 130; chat cancellation followed by a successful recall turn for VEGA-6284; second-interrupt handling during a model request; and idle-input interruption. Only the cancelled run exit code was explicitly printed in that transcript. These are smoke checks, not reliability measurements.

Bash starts a separate POSIX session and checks cancellation and a monotonic deadline between output waits of at most 0.1 seconds. Cancellation or timeout sends SIGTERM to the process group, waits up to one second, then escalates to SIGKILL if needed. Cleanup continues draining output and reaps the direct process. Cancellation returns an observation with `cancelled: true`; normal completion returns `cancelled: false`; timeouts retain the `tool_timeout` error mapping. Descendants that leave the process group are outside this cleanup boundary.

Stdout and stderr each retain their first 20,000 characters after incremental UTF-8 decoding with replacement and universal-newline conversion. Each truncated flag becomes true only when decoded output exceeds its stream's limit. Reads use blocks of at most 64 KiB and continue discarding excess output, so retained capture memory does not grow with cumulative output. This limits output capture, not total memory used by the Agent or command. EOF flushes pending decoder state; completion requires both process exit and pipe EOF. Read/setup errors trigger process cleanup and propagate.

Local process tests verify simultaneous large stdout/stderr, nonzero exits, exact truncation boundaries, EOF decoding, continuous-output cancellation/timeouts, parent/child cleanup, SIGKILL escalation, and an exited group leader whose child holds output pipes. Focused tracemalloc checks bound Python allocations during 64 MiB of capture input and 16 MiB of real command output; these are not whole-process RSS measurements. Fixture PID disappearance and direct-process reaping pass without emergency watchdog intervention or model API requests.


## Model Response Tracing

Each model call that returns a response emits model_response, with the same run_id and step as its request. elapsed_seconds measures the model adapter call and excludes lifecycle callbacks. prompt_tokens, completion_tokens, and total_tokens report provider usage for that response; absent usage appears as null rather than zero. These events also cover incomplete responses and responses followed by cancellation. Failed model calls emit no response event. CLI tracing displays these fields automatically. Per-response events are not stored in session history; per-run usage is saved separately as described below.

## Model Failure Tracing

When a model adapter call raises an exception, the runtime emits `model_failed` with the request's run ID, step and attempt, adapter elapsed time, error category, fixed safe description, retryability, and optional HTTP status. The DeepSeek adapter classifies SDK errors and retains the original exception as its cause. Timeout, connection, HTTP 408/429, and HTTP 500-599 failures are retry candidates; authentication, permission, other client errors, invalid responses, and unknown failures are not. Runtime retries are opt-in; SDK retries remain disabled.

Terminal errors and exhausted retries propagate after the failed event. Failed attempts do not fabricate responses, history messages, or token usage. Existing tools are not repeated and their side effects are not rolled back. The CLI reports normalized terminal model errors with exit code 1, closes its resources, and preserves completed session files after failed chat turns. Successfully returned incomplete responses retain the existing `model_incomplete` behavior. See [Agent Contracts](docs/schemas.md#model-failure-events) for the classification policy and exception boundaries. All 640 offline tests pass; no provider API requests were made during verification.

## Model Request Retries

Both commands accept `--max-model-retries` (default 0, range 0-10), `--retry-base-delay` (default 0.5 seconds), and `--retry-max-delay` (default 8 seconds). For example:

```bash
uv run python -m agent_harness.cli run "Inspect README.md." --max-model-retries 2 --retry-base-delay 0.5 --retry-max-delay 4
```

A retry limit of 2 allows at most three requests per step. Only retryable `ModelError` instances are retried. Delays double from the base to the configured cap without jitter; delays must be finite and nonnegative, with the cap at least as large as the base. Zero delays are supported. Invalid policies are rejected before constructing the model client.

Model request, response, and failure events include `attempt`, starting at 1 for each step. `model_retry` records the failed attempt and planned delay; cancellation may prevent the next request. The step budget and `model_calls` count successful adapter returns, including incomplete responses. Failed attempts do not consume a step or increase usage coverage counts. Each new step receives its own retry budget.

Backoff polls cancellation at intervals of at most 0.1 seconds. The first Ctrl+C during backoff cancels the run without another model call; a second interrupt retains the existing immediate-interruption behavior. Response latency excludes backoff and earlier failed attempts. Synchronous requests still cannot be cooperatively interrupted while running. Retries do not establish that a failed request was unprocessed or unbilled by the provider. Retry-After handling and jitter are not implemented.


## Per-Run Token Usage

Each new run aggregates provider-reported prompt, completion, and total tokens, with reported_calls and missing_calls tracking coverage. CLI summaries label these values as reported tokens and show usage coverage, for example 1/2 when only one of two responses reports usage. Reported zeros remain valid measurements. Totals reset per turn and remain available on incomplete or cancelled results, including a zero-call cancellation.

Finished events include the usage object. Version-1 sessions save it and validate that coverage counts match model_calls. Legacy files with absent or null usage still load and display token usage as unavailable; their next turn starts fresh statistics. These totals are neither token estimates nor monetary cost calculations.

## JSONL Trace Files

Both commands accept `--trace-file PATH`, for example:

```bash
uv run python -m agent_harness.cli run "Inspect README.md." --trace-file trace.jsonl
uv run python -m agent_harness.cli chat --trace-file trace.jsonl --session-file session.json
```

Events are appended as UTF-8 JSON lines and flushed after each event, while stderr tracing remains enabled. A chat invocation shares one writer across turns; `/reset` leaves the trace intact. Later invocations append to prior records. Nonempty existing files must end with a newline; parent directories are not created automatically. Trace and session paths that resolve to the same path are rejected before files are opened.

The CLI owns and closes the writer through ExitStack, including EOF, cancellation, initialization errors, and model errors. Storage failures stop execution and retain the existing error exit code 1. They do not retry tools or fabricate a finished event. The file contains events only, without answers, prompts, notices, or summaries. Each event has the same serialized fields as stderr tracing, including nested usage and null values.

This writer supports one writing process. It does not validate earlier records, repair partial writes, synchronize competing writers, or guarantee durable storage through fsync. Resolved-path comparison does not detect distinct hard links to the same file.
