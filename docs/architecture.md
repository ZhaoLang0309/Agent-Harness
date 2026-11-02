# Runtime Architecture

This document describes implemented runtime ownership. The target
[enterprise Harness core](enterprise-harness.md) includes RAG, context, memory and
workflow as Layer 1 capabilities; functional/business plugins belong to Layer 2
and enterprise adaptation to Layer 3. Those target capabilities are not implied
by current per-invocation RunState or completed-session storage. The
[internal service assistant](enterprise-service-assistant.md) is a reference
application, not the whole product scope.

The synchronous and async Python runtimes share runtime_controller.RunController for state transitions. The entry-point drivers retain synchronous/awaited I/O and cancellation ownership. The post-P4 refactor established these boundaries while preserving CLI/session contracts. Caller-owned permission decisions sit at the dispatch boundary; the CLI supplies a console policy. P9a adds an async entry point using the same result/configuration/history contracts. Evaluation remains paused.

## Reading Order

The opt-in [local RAG baseline](rag-baseline-pipeline.md) assembles MLX models and
embedded Chroma in `rag.local.local_pipeline`. `RAGPipeline` reuses existing
BM25/RRF/context packing and adds full-candidate reranking. The composition
context owns model lifetime; UI shutdown joins the active worker before releasing
models. `Knowledge` is the shared prepare/corpus boundary consumed by the UI.
Grounded-answer validation and session envelopes remain application concerns;
the Agent runtime does not acquire model-specific or database responsibilities.

Applications start with the supported exports in agent_harness.__init__. The two
drivers delegate state decisions to runtime_controller.RunController. Each run
uses a structural registry snapshot for both declarations and dispatch. CLI
presentation and completed-history ownership live in cli_output and cli_session;
cli_async no longer imports the main CLI. See [Foundation Consolidation](foundation-refactor.md)
for deliberate boundary changes and verification limits.

Start with these files in VS Code:

| Order | File | Responsibility |
| --- | --- | --- |
| 1 | `src/agent_harness/agent_loop.py` | Read the synchronous I/O driver calling the shared controller and request/dispatch owners. |
| 2 | `src/agent_harness/run_state.py` | Own per-run history, counters, usage, cancellation feedback, and construction of normal outcomes/finished events. |
| 3 | `src/agent_harness/model_call.py` | Own request attempts, failure classification events, retry budgets, backoff, and adapter timing. |
| 4 | `src/agent_harness/dispatch.py` | Parse and validate one tool call, execute its handler once, and serialize correlated success or expected-error feedback. |
| 5 | `src/agent_harness/history.py` | Copy/trim completed conversation history and serialize assistant messages without executing anything. |
| 6 | `src/agent_harness/cli.py` | Assemble clients, tools, trace storage and sessions; bridge SIGINT; display command results. |
| 7 | `src/agent_harness/cli_args.py` | Define argument parsing and defaults without constructing resources. |
| 8 | `src/agent_harness/cli_permission.py` | Own console approval modes, escaped request display, and cancellable POSIX input. |
| 9 | `src/agent_harness/process_output.py` | Incrementally decode bounded text and drain both subprocess pipes without retaining excess output. |
| 10 | `src/agent_harness/context.py` | Own strict estimate snapshots, the estimator interface, baseline estimation, snapshot isolation, and limit comparison. |
| 11 | `src/agent_harness/context_serialization.py` | Measure deterministic UTF-8 JSON input for the baseline estimate. |
| 12 | `src/agent_harness/history_validation.py` | Validate shared completed-session and request protocol boundaries without importing session persistence. |
| 13 | `src/agent_harness/compaction.py` | Own compaction configuration and search copied candidates by removing whole oldest completed turns. |
| 14 | `src/agent_harness/context_preparation.py` | Prepare a logical request's context and return a stop reason or readiness before request retries begin. |

`usage.py` provides immutable usage snapshots and their accumulation. `retry.py` provides the validated retry policy and cancellable waiting. `permissions.py` defines permission requests, immutable decisions, and callable policy types. Provider transport remains in `providers/`, while tool registration and handlers remain in `tool_registry.py` and `tools/`.

`validation.py` owns reusable primitive constraints, strict/frozen model bases, and cached adapters for raw boundary values. `schema.py` owns JSON and tool-result shapes. Usage, retry, run-limit, permission, tool-input, and session models reuse these definitions without importing primitive constraints from another feature. Domain-specific ranges, field relationships, callback result checks, and protocol state remain with their owners. See [Shared Types and Validation](validation.md) for the import reference and model-policy differences.

`tools/bash.py` owns command construction, process lifetime, deadlines, cancellation, and process-group signals. It passes binary pipes to one `ProcessOutputCollector`, which owns a selector and separate `BoundedTextCapture` instances for stdout and stderr. Capture uses incremental UTF-8 decoding and newline conversion, retaining only a bounded prefix. Each poll reads at most one 64 KiB block per ready stream. The same collector drains during normal execution and termination, preserving captured prefixes through cleanup. Process exit and pipe EOF are checked separately because descendants can retain pipes after the direct process exits. If reading or setup fails, Bash has a forced-stop fallback that does not depend on the reader, then propagates the original error. This helper does not change runtime orchestration, event types, or session storage.

## One Run

`run_agent()` copies the caller's tool context and obtains history from `history.prepare_messages()`. A `RunState` belongs to that invocation only. Configuration, the registry, cancellation, and the model remain caller-supplied.

Before each logical model step, the loop calls context_preparation.prepare_context(). This helper owns context estimation, budget checks, compaction commit, context events, and their cancellation checkpoints. It returns None for readiness or a stop reason (cancelled/context_limit_exceeded); the loop owns finishing the run. Observation-only and budget-enabled runs share one measurement/event path. context.py gives estimators deep-copied inputs and requires a strict ContextEstimate. The event identifies the upcoming request step. Model-request retries remain below this boundary and reuse the prepared history; tool feedback is measured at the next step. Estimated input is separate from provider usage and does not enter session metadata. Disabled accounting retains the existing execution/event path. The initial JSON-byte heuristic is approximate; callers can inject a model-specific estimator.

On overflow, compaction.py searches copied histories by removing one eligible oldest completed turn at a time and reestimating. It protects the system message, the entire active turn, and the policy's recent completed turns. Candidate construction slices the remaining turns; unchanged outcomes share one copied fallback result. history.py splits request history using the shared validator in history_validation.py; persistence uses that validator in completed mode. Neither validation nor compaction imports session.py, avoiding a persistence/history dependency cycle. Context preparation commits only a fitting candidate after checking cancellation, then emits context_compacted. No fit or cancellation during search preserves original history; cancellation from the committed event retains reduced history without sending a request. Retries reuse the committed messages. CLI parsing and assembly expose the policy through RunLimits, and completed sessions save the reduced messages without a schema-version change. CLI limits assembly remains in cli.py; the unused empty cli_limits.py scaffold was removed.

For each step, `model_call.generate_with_retries()` returns a response with its attempt number and adapter elapsed time, returns `None` on cooperative cancellation, or propagates a terminal exception. Tools execute only after a successful model response and stay outside the retry loop.

The loop records response counters and usage before emitting the response event, then appends the assistant message. Response classification precedes the post-response cancellation checkpoint so incomplete responses retain their existing precedence. A final response finishes directly; a tool response must pass the whole-batch budget check before any handler executes.

Each dispatched tool records its started event, appends feedback, then emits its finished event. Cancellation preserves already executed observations and adds matching failure feedback for pending calls. The final allowed model step still executes an admissible tool batch before ending with `max_steps_exceeded`.

Between argument validation and handler execution, dispatch evaluates an optional per-run permission policy using a copied argument snapshot and the run's cancellation signal. Denial returns `tool_denied` feedback without invoking the handler. It still counts as a dispatch attempt; the started event does not guarantee handler execution. Policy failures propagate outside handler error conversion. The loop supplies the policy without modifying registry state, model retry behavior, or session storage.

The CLI propagates approval mode from argument parsing through chat and single-turn assembly. `run_cli_turn()` creates a fresh `ConsolePermissionPolicy` with the same per-turn cancellation event supplied by dispatch. Default ask requires stdin and stderr terminals and displays the full validated request on stderr. Explicit allow/deny bypass terminal access. The policy owns presentation and approval input; the runtime continues to own budgets, denial feedback, and cancellation outcomes. POSIX input polls at 0.1-second intervals and reads one byte at a time to avoid consuming the next chat line. EOF sets the event in normal execution; the SIGINT handler still only sets its closure flag on the first interrupt. Prompt text never enters the event sink or JSONL trace.

`RunState.finish()` constructs the `AgentRun` and matching finished event from the same fields. `RunState.cancel()` first appends skipped-tool feedback and uses that shared finish path. These methods replace repeated bundles of history, counters, run ID, usage, and observer arguments in every exit branch.

## Boundaries and Compatibility

- `AgentRun` is defined in `run_state.py`; the existing import from `agent_harness.agent_loop` still works. Persistence imports the outcome directly and no longer depends on the orchestration module.
- `execute_tool_call` is defined in `dispatch.py` and remains available from `agent_harness.agent_loop`.
- Private helpers previously imported by tests have moved to their owning modules or become `RunState` methods. Tests now patch timing/backoff in `model_call.py`.
- `RunState` is runtime bookkeeping, not a new persisted session model. Session version 1 and usage coverage rules are unchanged.
- Observers remain synchronous and exceptions propagate. They do not authorize tool execution or control permissions.
- CLI argument parsing remains accessible as `cli.parse_args`. `cli.main()` uses one `ExitStack`: the model closes before the trace writer, including error and interrupt paths.

## Async Execution

I1's tool_recovery.py owns an optional per-invocation repair budget and successful
action ledger shared by sync/async dispatch logic. The dispatcher records failure
origin and captures validated action keys before handler entry. The loops emit
decision events on the normal observer thread and stop/pair remaining calls
through RunState. Permission policy and model retry code remain independent.
See [Bounded Tool Recovery](tool-recovery.md) for the decision table and drills.

The async path starts in async_agent_loop.py, awaits bounded attempts in async_model_call.py, and bridges existing tool dispatch in async_dispatch.py. async_support.py owns native-operation task cancellation/joining and the shielded synchronous worker. AsyncDeepSeekModel awaits the SDK async client and shares public provider error classification with DeepSeekModel through providers/errors.py. It is closed by its creator, never by the loop. No second registry or persisted result type was introduced.

Cooperative signals produce normal cancelled results after owned work settles; external Task.cancel sets the run signal and propagates CancelledError without a normal finished event. Synchronous tools and permission policies run in the worker; native async handlers run on the event loop; lifecycle observers and context estimation remain short synchronous callbacks in the event-loop thread. Noncooperative blocking tools can delay cancellation until they finish. Cleanup only joins helper-owned tasks, so concurrent runs retain separate signals, history, counters, and request ownership even when sharing a model client. See [Async Runtime](async-runtime.md) for the cancellation race and ownership contracts. The CLI defaults to sync execution and has an optional async/stream/MCP path owned by cli_async.py.

For stream=True, the request layer calls stream_response.collect_stream_response under the same cancellation owner. stream_assembly.StreamAccumulator handles one choice and interleaved tool fields; it does not execute tools or modify run state. stream_types separates provisional text callbacks from lifecycle events and distinguishes observer failures from model failures with progress metadata. The request layer retries only before text/tool payload, and the loop receives a complete response only after EOF and stream exit. async_support.await_cleanup shields/join async close work, including cancellation during normal exit. The adapter owns per-response closure; the caller still owns the reusable client. See [Streamed Responses](streaming.md) for a reading order and observable contracts.

## Inspecting the Diff

In VS Code, compare the refactor commit with its parent, starting with `agent_loop.py` and `cli.py`. Open the new modules alongside them to follow the moved responsibilities. For future uncommitted changes, use Source Control; new untracked modules appear separately until staged.

The refactor is separate from P5 feature work. The project-local `.codex/config.toml` is preserved outside the refactor commit.

## Verification

F1 adds 10 boundary checks, takes the full suite from 630 to 640, and encodes
source-distribution rebuild plus installed-wheel tests in CI. Remote CI is still
unverified. Registry isolation, import direction, public entry points, metadata
validation, and CLI session preservation are checked without live model calls.

The P10 integration foundation adds json_schema.py, mcp_client.py,
instructions.py, and cli_async.py. Remote schemas adapt to ToolArguments;
shared dispatch preparation owns validation and permissions for both handler
kinds. A dedicated connection task owns SDK cancel scopes and process lifetime.
The CLI composes resources and applies tool selection after discovery; it adds
no Agent decision logic. See [Tool Integrations](tool-integrations.md).

All 640 offline tests pass on 2026-10-27, including 56 streaming checks, 38 earlier async checks, 11 release checks, 30 compaction checks, 33 earlier context checks, 12 shared-validation checks, 23 runtime permission tests, 34 CLI approval tests, 17 output-capture/collector tests, and 11 earlier real Bash process tests. Async checks include two additional real Bash cancellation/reaping tests that needed no watchdog intervention. Streaming checks cover assembly, usage placements, safe retry/no-replay, partial-state isolation, observer origin, concurrent streams, and cancellation during read/normal close. They also pass with RuntimeWarning treated as an error. Existing complete-response, synchronous, permission, context, and bounded-output behavior remains passing. No tests are skipped or deleted, and no provider API requests were made.

Packaging uses the existing cli.main as the installed agent-harness entry point without an extra wrapper. examples/prepare_demo.py creates fixed input workspaces independently of the runtime. MANIFEST.in includes that generator, documentation, lock file, and environment template in the source archive; the runtime wheel contains package modules and entry-point metadata, including async and streaming modules. The extracted archive's 640 tests also pass against a wheel rebuilt from that archive and installed with locked dependencies into a fresh non-editable environment. Command help works outside the checkout with no PYTHONPATH or credentials. The workflow is configured for offline CI, but remote Actions execution and live provider demonstrations were not run. See [CLI Installation and Demonstrations](cli-release.md) for commands and the exact validation boundary.

During the post-P4 refactor, an additional comparison with its committed baseline covered 11 scenarios: direct completion, a tool round trip, step exhaustion, incomplete response, cancellation before dispatch and at request/response/tool checkpoints, retry recovery, retry exhaustion, and an unexpected model exception. Outcomes, histories, event payloads/order, usage, and request counts matched after normalizing run IDs and elapsed time. This is focused historical equivalence evidence, not a claim about all possible inputs or provider reliability. No provider API requests were made.


## Local Browser Application

The optional `web` package is an application adapter, not a second agent loop.
`web.__main__` loads explicit backend configuration, binds Uvicorn to loopback
and supplies owned model factories. `web.app` serves bundled assets and validates
authenticated same-origin API calls. `web.controller` admits one active run,
bridges synchronous permission callbacks to UI decisions and invokes
`run_agent_async`; it never duplicates RunController transitions. Completed
history uses the existing session schema/atomic save, partitioned by workspace.
Static message presentation is isolated in message-renderer.js: user/tool data
remains text; Marked tokens become allowlisted DOM elements for assistant Markdown.
The browser groups calls and observations by call ID, keeps live output provisional,
and moves completed output into history without duplicating the turn. No HTML
from model/tool content is inserted into the DOM as markup. See [the UI guide](ui-agent-baseline.md)
for cancellation, reconnect, resource ownership and scope limits.
