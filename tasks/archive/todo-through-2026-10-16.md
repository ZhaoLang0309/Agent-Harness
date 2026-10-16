# Stage 1: Minimal Agent Loop

## Current Source Snapshot

The tasks below preserve the original teaching sequence. The learner completed and reviewed a minimal loop before moving to real tools. Its source and tests are no longer present in this snapshot.

`execute_tool_call()` and `run_agent()` are implemented in `src/agent_harness/agent_loop.py` and have passed focused offline checks. The loop now depends on the `ChatModel` protocol. Four offline tests are now preserved in `tests/test_agent_loop.py`. The CLI is implemented and covered by nine additional offline tests. The first live repository-inspection task completed with the expected README heading and path after two model calls, based on learner-provided CLI output; further failure and multi-tool coverage remains pending.

Acceptance criteria for the next exercise:

- [x] Use consistent `agent_harness.*` imports so all tools share one registry instance.
- [x] Implement serialized tool success and expected-error feedback in the dispatcher.
- [x] Normalize the empty-name error code to `unknown_tool`.
- [x] Verify successful calls, malformed JSON, missing/extra arguments, filesystem errors, mocked timeouts, and exactly-once failure execution offline.
- [x] Each supported tool call in a valid tool response receives a matching tool-result message.
- [x] Multiple tool calls in one response are handled before the next model request.
- [x] Expected parsing, argument, filesystem, and timeout errors become tool feedback.
- [x] Model-call limits and incomplete responses have explicit termination reasons.
- [x] Offline checks pass before running a real repository-inspection task.
- [x] Generate tool declarations once per run and reject unsupported tool types explicitly.
- [x] Define a model protocol and remove the loop's concrete provider dependency.
- [x] Preserve direct completion, last-step tool execution, and a tool round trip with request-history snapshots in offline tests.
- [x] Preserve refusal to execute truncated tool calls in an offline test.
- [ ] Preserve additional incomplete-response, multi-tool, and expected-error cases in offline tests.
- [x] Extract shared workspace-file resolution and verify read pagination and path boundaries.
- [x] Implement the exact-text edit tool for an existing workspace file.
- [x] Verify deletion, overlapping-match rejection, no-op writes, newline preservation, atomic-write cleanup, and agent edit dispatch offline.
- [x] Verify a live edit task in a disposable workspace from learner-reported results: read, edit, read; Status changed from draft to ready.
- [x] Compare the original snapshot immediately before replacement; preserve detected external changes and clean temporary files.
- [x] Classify conflicts, missing files, and permission errors separately; verify scripted-model reread/edit recovery and its step limit.
- [ ] Evaluate real-model conflict recovery on controlled tasks.
- [ ] Address the remaining race between the final check and replacement if stronger concurrency guarantees are needed.
- [x] Add an agent CLI with offline argument, output, exit-code, and cleanup tests.
- [x] Verify a live README-heading task from learner-provided CLI output (completed; two model calls).
- [x] Expose correlated model/tool lifecycle events through a callback and CLI stderr.
- [x] Verify CLI tracing with a fake model and a real temporary-file read.
- [x] Verify a live CLI trace: read success on step 1, second model request, completion, and matching run/call IDs.

## Mentor-Supplied Foundation

The schema definitions, typed loop adaptation, and behavioral test scaffold are provided directly. Earlier design and loop tasks below remain learning checkpoints; manual transcription is not required. The learner has already written the first working loop.

The host now records assistant messages and matching tool feedback before continuing the loop. Verification includes 185 passing persistent offline tests and additional temporary offline scripts using fake models; it did not make API requests. The remaining work is listed above.

## Task 1: Define the Execution Contract

**Description:** Write a short English design note describing the messages exchanged by a model, the host loop, and a tool. Use the example request: "Add 17 and 25 using the add tool."

**Acceptance criteria:**
- [ ] Describe final-answer and tool-call responses, including tool name, arguments, and call ID.
- [ ] Show the ordered history from user request through tool result to final answer.
- [ ] Explain who executes tools and how the loop terminates.

**Verification:** Walk through the example and explain why another model call is needed after tool execution.

**Dependencies:** None.

**Files likely touched:** `docs/agent-loop.md`.

**Estimated scope:** Small.

## Task 2: Implement a Deterministic Tool Round Trip

**Description:** Implement a fake model, an `add` tool, and a host loop. The fake model first requests addition and then produces a final answer from the tool result in history. No external API is required.

**Acceptance criteria:**
- [ ] The host dispatches the fake model's tool call and records its result with the matching call ID.
- [ ] The next fake-model response reads the recorded result and produces `42`.
- [ ] Final output includes a termination reason and model-call count.

**Verification:** Run the CLI example and inspect the ordered messages; change the arguments and verify that the answer changes.

**Dependencies:** Task 1.

**Files likely touched:** `main.py`.

**Estimated scope:** Small.

## Task 3: Bound Execution and Expose Failures

**Description:** Add a maximum model-call count and explicit handling for unknown tool names and invalid addition arguments. Choose and document whether tool errors end the run or become tool-result messages.

**Acceptance criteria:**
- [ ] A fake model that always requests a tool stops at the configured limit, without an extra model call.
- [ ] Unknown tools and invalid arguments produce explicit failures under the documented policy.
- [ ] Focused automated tests cover successful completion, the call limit, and both error cases.

**Verification:** Run the focused test suite and explain the off-by-one boundary for the limit.

**Dependencies:** Task 2.

**Files likely touched:** `main.py`, `tests/test_agent_loop.py`, `pyproject.toml`.

**Estimated scope:** Medium.

## Checkpoint: Explain and Demonstrate

- [ ] Explain the difference between a model response, a tool call, and host execution.
- [ ] Demonstrate successful completion and bounded failure.
- [ ] Review the implementation with the mentor before adding a real model API.
- [ ] Confirm the next product slice and provider setup.

## Current Exercise: Tool Execution Budget

- [x] Validate an independent positive-integer `max_tool_calls` limit.
- [x] Reject an oversized batch in full with matching failure messages and an explicit termination reason.
- [x] Count dispatcher attempts, including expected failures, and preserve the count in run outcomes and final events.
- [x] Allow final-answer requests after exact budget exhaustion, within the model-step limit.
- [x] Expose `--max-tool-calls` and verify offline budget boundaries.
- [x] Include both model-call and tool-call counts in a readable CLI summary; all 80 offline tests pass.

## Checkpoint: Caller-Owned Runtime Configuration

- [x] Require a validated caller-supplied system prompt.
- [x] Use the supplied registry for both declarations and dispatch.
- [x] Move built-in discovery and the default prompt to CLI assembly.
- [x] Verify empty registries, same-name handlers in independent registries, unavailable tools, and invalid prompts offline.
- [x] Verify client cleanup if CLI discovery fails.
- [x] Pass all 80 offline tests without API requests.
- [ ] Design generic evaluation cases and graders after stabilizing the runtime interface; the read-specific module is deferred.

## Current Exercise: In-Memory Conversation Continuation

- [x] Preserve completed history and append the next user input.
- [x] Deep-copy nested tool-call messages.
- [x] Reset counters, budgets, and lifecycle IDs for each turn.
- [x] Preserve previous history after model exceptions.
- [x] Reject unfinished runs and changed system prompts.
- [x] Reject empty history with `ValueError`.
- [x] Reject missing system-message content with `ValueError`; all 85 offline tests pass.

## Current Exercise: Interactive CLI

- [x] Add optional task and interactive-mode arguments.
- [x] Retain the latest completed run after an unfinished turn.
- [x] Skip blank input and recognize commands with surrounding whitespace.
- [x] Keep client ownership in `main()` and handle interrupts/runtime errors there.
- [x] Return the interactive exit code from `main()` before single-run output.
- [x] Continue immediately after `/reset` without a model request.
- [x] Reject any supplied task in interactive mode, including an empty string.
- [x] Catch `EOFError` only around input acquisition.

All 94 offline tests pass, including real-loop interactive history and reset checks with a fake model. A learner-reported live interactive smoke check confirmed heading recall without tool calls and loss of the prior file context after `/reset`.

## Current Exercise: Session Persistence

Implement version-1 completed-run JSON storage in `session.py`, with basic payload validation, same-directory atomic replacement, and reconstruction of `AgentRun` on load. CLI integration remains a later slice.

- [x] Correct root/run validation and ensure invalid input raises `ValueError`.
- [x] Validate message containers and final assistant messages.
- [x] Accept `Path` inputs and preserve native file-read errors.
- [x] Reconstruct `AgentRun` with keyword arguments on load.
- [x] Verify round trips, Unicode and empty answers, invalid payloads, failed serialization, and replacement cleanup.

All 103 offline tests pass. Session storage is accepted; CLI save/load integration remains the next slice.

## Current Exercise: CLI Session Persistence

- [x] Add the session-file option and pass its expanded path to interactive mode.
- [x] Save completed turns before updating retained history.
- [x] Restrict the session-file option to interactive mode.
- [x] Call the keyword-only loader correctly and handle missing files without dereferencing `None`.
- [x] Propagate loading errors and interrupts to `main()` for reporting and cleanup.
- [x] Guard reset file deletion when no session path is configured.
- [x] Verify persisted-history restart, reset deletion, and unfinished-turn preservation end to end.

All 110 offline tests pass. CLI save/load, restart history, reset deletion, corruption and prompt mismatch, unfinished-turn preservation, and cleanup are accepted. A learner-reported live cross-process smoke check on 2026-10-12 confirmed recall of ORBIT-7391 after restart and absence of the code after reset and another restart.

## Current Exercise: History Protocol Validation

- [x] Validate user/assistant/tool ordering with a state machine.
- [x] Accept optional empty tool lists and assistant messages without content when requesting tools.
- [x] Validate call fields and nonblank IDs; reject duplicate IDs within a batch.
- [x] Match tool results exactly once, allow result reordering, and transition after each complete batch.
- [x] Invoke history validation inside payload validation for both save and load.

All 117 offline tests pass. History validation and its save/load integration are accepted, including missing assistant content, unordered results, duplicate or missing results, and cross-batch ID reuse.

## Current Exercise: Run/Chat CLI Commands

Evaluation development is paused at the learner's request. Replace the old positional-task/interactive flag interface with `run PROMPT` and `chat`, sharing workspace, budget, and system-prompt options. Session files belong to `chat` only.

- [x] Dispatch by command and pass the configured system prompt to both entries.
- [x] Define all shared arguments before constructing child parsers.
- [x] Validate only attributes present for the selected command.
- [x] Pass the migrated CLI, session, and custom-prompt tests.

All 120 offline tests pass. The run/chat command interface and configurable system prompt are accepted; evaluation remains paused.

## Live Run/Chat Checkpoint

The learner reported that all five live checks passed: one-turn custom-prompt answering, README inspection through read, interactive recall/reset, cross-process persistence, and rejection of a run/session-file combination with exit code 2. This is a smoke check, not a quantified reliability evaluation.

## Current Exercise: Per-Run Tool Selection

- [x] Add the shared tools option and distinguish omission from an explicit empty selection.
- [x] Pass the selected registry to both run and chat entries.
- [x] Complete decorator application and return the new registry from `select()`.
- [x] Validate name types before stripping whitespace.
- [x] Pass order, handler identity, declaration isolation, invalid-name, and real-loop dispatch-boundary tests.

All 127 offline tests pass. Per-run selection is accepted, including empty selections, invalid and duplicate names, copied declarations, and rejection of unselected tools without executing their handlers. Evaluation remains paused.

## Current Exercise: Complete-Turn History Limits

- [x] Validate optional positive-integer history limits before model requests and events.
- [x] Forward the option through both CLI entries and interactive turns.
- [x] Preserve previous-run validation when limiting to one turn.
- [x] Build a message list when retaining only the system message.
- [x] Slice the full history list and clamp retained-turn counts to available history.
- [x] Verify intact tool batches, nested isolation, and saved-session continuation after trimming.

All 134 offline tests pass. Complete-turn history limits are accepted for completed runtime histories, including tool-batch preservation, nested isolation, limits exceeding available turns, and saved-session continuation. Evaluation remains paused.

## Checkpoint: Shared RunLimits Configuration

- [x] Commit the learner-transcribed configuration and accepted prior work as a baseline.
- [x] Replace standalone runtime limit keywords with a required `RunLimits` object.
- [x] Derive CLI defaults from the configuration model and validate before client creation.
- [x] Reuse one validated object across interactive turns.
- [x] Migrate behavioral tests and verify strict fields, immutability, and unknown-field rejection.
- [x] Pass all 141 offline tests without API requests.

The learner authorized mentor implementation for this integration. Integration is included in the learner-requested Pydantic refactor commit. Evaluation remains paused.

## Checkpoint: Pydantic Session Structure

- [x] Define strict storage models and role-discriminated messages.
- [x] Reuse positive-integer and nonblank-string constraints.
- [x] Preserve the history state machine for ordering and tool-result pairing.
- [x] Preserve version-1 JSON, optional field presence, and provider extras.
- [x] Keep atomic replacement, original-file protection, and error propagation.
- [x] Verify structural error locations and round-trip compatibility.
- [x] Pass all 148 offline tests without API requests.

The learner authorized mentor implementation. This migration is included with the RunLimits integration in the learner-requested Pydantic refactor commit.

## Checkpoint: Pydantic Tool Parameters

- [x] Share primitive constraints across configuration, sessions, and tools.
- [x] Define strict built-in argument models beside their handlers.
- [x] Generate declarations from the same models used for dispatch validation.
- [x] Pass validated parameter objects to handlers and remove repeated primitive checks.
- [x] Preserve execution boundaries, empty edit replacements, and whitespace matching.
- [x] Verify invalid inputs prevent execution, defaults reach handlers, and selection stays isolated.
- [x] Migrate direct-call and custom-tool fixtures.
- [x] Pass all 158 offline tests without API requests.

The learner authorized mentor implementation. This migration is included in the learner-requested Pydantic refactor commit.

## Checkpoint: Shared Raw Nonblank Strings

- [x] Reuse the Pydantic nonblank constraint at raw runtime, CLI, tool-name, call-ID, and path boundaries.
- [x] Preserve field names and each boundary's error handling.
- [x] Retain valid whitespace and edit-specific empty-string semantics.
- [x] Leave interactive blank skipping and command recognition as control flow.
- [x] Pass all 163 offline tests without API requests.

The learner inspected these changes before the requested commit.

## Checkpoint: Validation Audit

- [x] Inspect remaining conditional checks across runtime, tools, sessions, CLI, and provider.
- [x] Reuse shared adapters for CLI positive integers and raw JSON object input.
- [x] Apply shared nonblank validation to API-key resolution before client creation.
- [x] Preserve protocol guards, filesystem checks, and CLI control flow.
- [x] Pass all 167 offline tests without API requests.

The Pydantic refactor and validation audit are included in the learner-requested commit. Evaluation remains paused.

## Current Exercise: Cooperative Cancellation

- [x] Add cancelled termination and correlated feedback for skipped tool calls.
- [x] Preserve actual attempts and completed observations when cancelling between tools.
- [x] Check cancellation after the final tool in a batch, including the last allowed model step.
- [x] Return the cancellation result before model dispatch and avoid request events for pre-cancelled runs.
- [x] Observe cancellation after the request callback and before actual dispatch.
- [x] Check cancellation after valid final-answer responses as well as tool responses.

All 176 offline tests pass. Cooperative cancellation is accepted, including pre-start event ordering, callback cancellation, response-time cancellation, pending-result feedback, and last-step tool accounting. CLI integration is implemented and verified offline.

## Checkpoint: CLI Cooperative Cancellation

- [x] Install and restore the SIGINT handler around each active turn.
- [x] Keep lock-taking event operations and buffered output outside the signal handler.
- [x] Use a fresh cancellation signal per turn.
- [x] Return 130 for cancelled run commands and second interrupts.
- [x] Continue chat after cancellation without overwriting completed history.
- [x] Preserve default interruption while waiting for input.
- [x] Verify actual local SIGINT delivery using a fake model.
- [x] Pass all 185 offline tests without API requests.
- [x] Verify cancellation and interruption behavior from learner-provided live terminal output.

Product implementation remains learner-written. Review tests and documentation were updated by the mentor; no Git commit was requested.

## Live Cancellation Checkpoint

Learner-provided terminal output on 2026-10-13 confirmed cancelled run completion with one model call, one tool attempt, and exit code 130; chat cancellation followed by a successful recall turn for VEGA-6284; second-interrupt handling during a model request; and idle-input interruption. Only the cancelled run exit code was explicitly printed in that transcript. These are smoke checks, not process-tree cleanup or reliability measurements.


## Checkpoint: Bash Process Lifecycle

Each run copies ToolContext and supplies its cancellation event. Bash uses Popen with captured pipes and a separate POSIX session, checks cancellation before the monotonic deadline, and polls communicate at intervals of at most 0.1 seconds. Cancellation and timeouts clean the owned process group with SIGTERM and a one-second grace period before SIGKILL escalation. Output is collected and the direct process is reaped. Normal and cancelled observations include a cancelled boolean; total timeouts still map to tool_timeout. Unexpected exceptions trigger cleanup and propagate.

All 198 offline tests pass, including five tests with real local subprocesses: output/nonzero exits, parent-and-child cancellation, timeout cleanup, ignored-SIGTERM escalation, and an exited leader whose child retains the output pipes. Fixture PIDs disappear without emergency watchdog intervention. No provider requests were made. Cleanup does not cover descendants that leave the process group, and captured output remains buffered in memory before truncation.

Product code remains learner-written. Tests and documentation were updated by the mentor. Evaluation remains paused. This checkpoint is included in the learner-requested Bash cancellation commit.


## Model Response Tracing

Every successful model.generate return emits a model_response event after incrementing model_calls and before recording or classifying the assistant message. The event shares run_id and step with its model_request. elapsed_seconds measures only generate using perf_counter; callback time is excluded. prompt_tokens, completion_tokens, and total_tokens are copied from provider usage for that response. Missing usage is represented as null, and reported zero values remain zero. Values are not accumulated across requests or turns.

Pre-dispatch cancellation and model exceptions emit no response event. Incomplete responses still emit a response event. Response callbacks may request cancellation; assistant history and correlated pending-tool feedback are preserved, and incomplete-response classification retains precedence. CLI JSON serialization automatically includes the new event. AgentRun and version-1 session storage are unchanged.

All 206 offline tests pass, including usage mapping and immutability, timing boundaries, per-response counters, callback cancellation, exception behavior, incomplete-response priority, and CLI null serialization. No provider API requests were made. Product implementation remains learner-written; tests and documentation are maintained by the mentor.


## Active Forward Tasks (2026-10-13)

The active stage ordering is in tasks/plan.md. Earlier unchecked exercises are preserved as historical records; the arithmetic fake-tool exercise is not the next assignment. Evaluation and real-model conflict grading remain paused. Concurrency changes to atomic edits require a concrete stronger-concurrency requirement.

All slices require focused mentor-written tests, the full offline suite, and documentation updates. Provider smoke checks are learner-run; automated tests use fake models. Likely file lists exclude mentor-owned tests/docs. Split a slice further if implementation grows beyond approximately five product files.

| ID | Complete behavior | Acceptance criteria | Dependencies | Likely product files/modules |
| --- | --- | --- | --- | --- |
| P1 (complete) | Report per-run usage | Count reported and unreported usage separately; reset per turn; persist compatible session metadata and show matching CLI/event summaries | Current tracing | agent_loop.py, event.py, session_schema.py, session.py, cli.py; provide any new schema file separately |
| P2 (complete) | Save structured traces | Optional JSONL destination; retain run/call IDs; handle file closure and write failures explicitly | P1 | trace.py, cli.py |
| P3 (complete) | Surface model failures | Record failed request attempts and provider error categories; preserve valid history; retain existing CLI error handling | P2 | providers/base.py, providers/deepseek.py, event.py, agent_loop.py, cli.py |
| P4 (complete) | Retry transient model requests | Bounded retries with cancellable backoff; distinguish attempts from successful responses; never retry tool side effects | P3 | retry.py, config.py, event.py, agent_loop.py, cli.py |
| P5a | Enforce tool permission policy | Decide before handler side effects; deny with correlated feedback; policy is outside prompts and event observers | P4 | permissions.py, tool_registry.py, agent_loop.py |
| P5b | Confirm tool actions in CLI | Display concrete validated actions; explicit allow/deny; document noninteractive behavior and cancellation | P5a | permissions.py, cli.py |
| P6 | Bound Bash output during capture | Drain both streams; cap retained output while command runs; preserve cancellation, timeout, and truncation metadata | P5b | tools/bash.py; add process I/O helper only if needed |
| P7a | Account for context size | Explicit provider-dependent accounting and limits; do not present estimates as exact usage; distinguish transcript and model context | P1, P6 | context.py, config.py, agent_loop.py |
| P7b | Compact context safely | Preserve system instructions and complete recent exchanges; save compatible compacted context; retain original history on compaction failure | P7a | context.py, agent_loop.py, session_schema.py, session.py, cli.py |
| P8 | Package the CLI release | Clean installation and CI checks; reproducible demos in two task domains; document limitations and architectural decisions | P7b | pyproject.toml, CI configuration, README.md, docs/ |
| P9a | Introduce async ownership | Keep the working sync path during migration; cancel/reap owned tasks; document async provider and tool boundaries | P8 | providers/base.py, providers/deepseek.py, async runtime module, tool_registry.py |
| P9b | Stream model responses | Assemble text and function arguments; execute only complete validated calls; preserve final message protocol and cancellation | P9a | provider streaming adapter, event.py, async runtime module, cli.py |
| P10a | Integrate one MCP server | Connect/discover/invoke/close; map validated external schemas and results; reject name collisions; handle disconnects | P9a | MCP adapter, tool_registry.py, CLI assembly |
| P10b | Load reusable instructions | Explicit paths and precedence; resolve references predictably; distinguish instructions from tool/output data | P10a | instruction loader, CLI assembly |
| P11 | Delegate a bounded task | Isolate child history and context; account for aggregate parent/child limits; propagate cancellation | P9b, P10a | child-run controller, tool registration, configuration |
| P12 | Serve isolated runs | Optional API with admission limits and event streaming; explicit authentication/session ownership; disconnect cancellation | P9b, P11 | service modules and persistence integration; split into separate request and storage slices |
| P13 | Resume generic evaluation | Only after learner requests resumption; define multi-domain cases, deterministic graders where possible, and reproducible baselines | Explicit learner request | evaluation modules and versioned fixtures; design before implementation |

### Release checkpoints

- [x] After P1-P4: response/attempt counters, failures, retries, cancellation and session compatibility agree.
- [ ] After P5-P7: permission decisions and output/context limits hold in the CLI workflow.
- [ ] After P8: a fresh environment can install and demonstrate the CLI product.
- [ ] After P9-P10: async cancellation, streaming histories and MCP lifecycle work together.
- [ ] After P11: delegation adds measurable capability without bypassing parent limits.

P1 and P2 are complete at commit 4c64c8e. P3 is complete at dc36e71. P4 is complete with 288 passing offline tests. Next assignment: P5a, tool permission policy before dispatch. Evaluation remains paused.

### Post-P4 Architecture Refactor (2026-10-16)

The learner requested a direct code refactor before P5. The mentor separated dispatch, model requests, history, run state, and CLI arguments; centralized finish/cancel snapshots and usage aggregation; and consolidated CLI resource cleanup with ExitStack. Product behavior, event ordering, retry semantics, CLI exit codes, and session format remain unchanged. Tests of moved private helpers now target their owning modules or state methods. All 288 offline tests pass, and 11 focused scenarios match the committed pre-refactor loop. No provider API requests were made. Changes are left uncommitted for inspection in VS Code; `.codex/config.toml` is preserved. Read `docs/architecture.md` for the module map and review order. P5a remains the next feature and evaluation remains paused.

### P4 Review (2026-10-16)

The mentor added 29 offline tests for retry configuration, bounded waits, model-request retries, cancellation, CLI traces, and signal cleanup. Existing fixture and serialization expectations now include retry configuration and attempt fields. All 288 offline tests pass with none skipped. An in-memory attempt-boundary mutation was detected by the zero-retry regression test without changing product files. No provider API requests were made. Product code remains learner-owned.

Verified behavior includes strict nested policy validation, capped exponential delay, zero-delay operation, monotonic bounded waits, signal-backed cancellation, actual local SIGINT handling, terminal-error propagation, retry exhaustion, per-step attempt resets, unchanged retry histories, exactly-once prior tool execution, response-only usage, incomplete-response handling, and matching CLI stderr/JSONL traces. Default retries remain zero, and SDK retries remain disabled.

- [x] Keep the public `run_agent()` signature compatible and read policy from `limits.retry`.
- [x] Include the initial attempt when `max_retries=0` and allow exactly `max_retries + 1` attempts.
- [x] Continue after successful backoff, return `None` after cancelled backoff, and use bare `raise` for terminal failures.
- [x] Let the helper own request events and use `step=model_calls + 1`.
- [x] Handle a helper `None` result directly through `_cancel_run()`.
- [x] Keep only `model.generate()` inside the protected try block.
- [x] Annotate helper `tools` as the SDK tool declaration list.
- [x] Pass the retry tests and full offline suite and update behavior documentation.

### P3 Review (2026-10-14)

The mentor added 23 offline tests and updated two earlier failure-event expectations to the new contract. All 259 offline tests pass, including table-driven HTTP classification, with no skipped tests. An in-memory mutation that changed timeout retryability was detected by its regression test without modifying product files. Model requests are mocked; no provider API requests were made. Product code remains learner-owned.

- [x] Define `_classify_api_error(error)` at module scope and pass the caught SDK exception from `generate()`.
- [x] Use string categories and boolean retryability, including the unknown fallback.
- [x] Use fixed English descriptions for connection, response-validation, timeout, empty-choice, and HTTP failures.
- [x] Use bare `raise` in the runtime exception handler to preserve the original traceback without an extra runtime frame.
- [x] Pass provider/runtime/CLI regression tests and the full offline suite.

Passing checks cover failed-event timing and correlation, safe unknown-error events, no automatic retry, exactly-once prior tool execution, unchanged previous history, cancellation boundaries, callback failure propagation, incomplete-response behavior, immutable event serialization, CLI stderr/JSONL equality, resource cleanup, and preservation of completed session files after failed turns.


## Per-Run Usage Aggregation

RunUsage is a strict immutable Pydantic model. Token fields sum only reported provider usage for the current run; reported_calls and missing_calls make coverage explicit. A reported zero counts as available usage, while absent usage increases only missing_calls. Accumulation is independent of event observers and resets on each run rather than inheriting previous-session totals.

Every normal termination path, including pre-start cancellation, returns a usage snapshot. RunFinishedEvent carries that same snapshot. The CLI prints reported token totals and reported-call coverage, converts nested RunUsage to a JSON object for finished events, and displays unavailable for legacy records with usage=None.

Version-1 sessions optionally store usage. Missing or null usage loads as None; new statistics round-trip through the shared model. Present usage must have reported_calls + missing_calls equal to model_calls. Invalid snapshots are rejected before replacing an existing session file.

All 218 offline tests pass, covering strict fields, immutable accumulation, normal and cancelled exits, observer-free statistics, session restart/reset, legacy files, count validation, and CLI serialization. No provider requests were made. Tests and documentation are mentor-maintained; product code remains learner-written.
