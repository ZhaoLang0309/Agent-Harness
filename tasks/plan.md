# Agent Harness Learning Plan

## Objective

Build a Python agent product from first principles while developing the ability to explain, implement, test, debug, and operate each component independently. Conversations use Chinese; code, comments, and repository documentation use English.

## Mentoring Workflow

1. Explain the mechanism and relevant tradeoffs.
2. Assign one complete behavior with observable acceptance criteria and a manageable scope.
3. The mentor provides complete reference files in conversation; the learner transcribes them and independently implements core behavior.
4. The mentor reviews correctness, failure handling, and maintainability.
5. Verify behavior and record lessons before adding complexity.

Provide schemas, configuration, directory setup, and adapter boilerplate as one complete file at a time, with concise explanations. The mentor writes, maintains, and executes tests directly; the learner focuses on agent implementation and understanding the tested behavior. Scope core exercises around a complete behavior rather than individual imports or lines. State all involved files, required helper functions, and acceptance criteria upfront, and give progressive hints. Split further only when the behavior is complex or the learner needs support. Transcription and recall are the learner's preferred practice for routine patterns. For core agent behavior, use hints before complete solutions unless requested otherwise. Do not edit files without explicit authorization. After the initial repository snapshot, the learner makes subsequent commits manually. Completion requires understanding as well as working code. Do not claim performance or reliability without measured evidence.

Core exercises cover loop termination, tool dispatch and validation, error recovery, state persistence, cancellation, execution budgets, and evaluation. These are engineering topics to practice and discuss; interview frequency varies by role and employer.

## Proposed Product

A reusable Python agent runtime with configurable prompts, pluggable tools, and a practical CLI. Repository inspection and editing are initial capabilities and evaluation cases. The runtime should also support other task domains through caller-supplied configurations.

## Current Checkpoint

The current package contains a DeepSeek adapter, a shared tool registry, Bash/read handlers, a dispatcher, and a synchronous bounded agent loop using the `ChatModel` protocol. Installed-package imports and tool discovery have been verified. Offline checks cover dispatch errors, message conversion, multiple tool calls, tool-error feedback, completed and incomplete responses, step limits, generating tool declarations once per run, and using a fake model without inheritance. These checks made no API requests. Four cases are now preserved in `tests/test_agent_loop.py`: direct completion, tool execution on the last allowed step, a tool round trip that verifies request-time history snapshots, and refusing to execute truncated tool calls. The remaining cases still need persistent tests. The agent CLI is implemented, with nine additional offline tests for arguments, output, exit codes, and client cleanup. The suite now contains 185 persistent tests. All 185 tests pass, including tool-budget boundaries and CLI counter output. On 2026-10-10, learner-provided CLI output showed a live README-heading task completed with the expected heading and file reference after two model calls. This is a single smoke check, not a reliability evaluation. Correlated lifecycle events are implemented and displayed by the CLI, with offline ordering and integration checks. Learner-provided live tracing confirmed a successful read on step 1 followed by a second model request and normal completion, with consistent run and call IDs. Exact-text editing is implemented and tested offline, including atomic replacement, no-op edits, deletion, and ambiguous-match rejection. The learner reported a successful live read/edit/read task in a disposable workspace, with the file status changed from draft to ready. A final content check now detects modifications present before replacement and returns tool failure feedback without overwriting them. The check-to-replace race remains; the evaluation runner remains pending. The earlier fake-model implementation and test files are not included in this snapshot.

## Architecture Decisions

- Start with a deterministic fake model to isolate orchestration from API setup.
- Add a real model through a small adapter after the loop works.
- Use explicit messages, tool calls, tool results, and termination reasons.
- Use OpenAI SDK types for Chat Completions messages and project-owned types for tool-result payloads. Keep callable interfaces beside their execution context; see `docs/schemas.md`.
- Begin with synchronous execution and a command-line interface.
- Add abstractions only when concrete requirements justify them.
- Begin with inspection tasks. The local Bash runner is unrestricted; add execution isolation and permission controls before treating it as a production-safe environment.
- Add evaluation before expanding product scope.

## Roadmap

| Stage | Deliverable | Evidence of understanding |
| --- | --- | --- |
| 1. Minimal loop | Fake model selects a tool and returns a final answer | Explain message history and bounded termination |
| 2. Real model | One provider adapter and validated tool arguments | Diagnose model, parsing, and tool failures separately |
| 3. Useful product | Scoped repository inspection through a CLI | Demonstrate a real task with verifiable file references |
| 4. Reliability | Timeouts, retry policy, budgets, and structured traces | Reproduce failures and explain recovery decisions |
| 5. Evaluation | Versioned task set and reproducible evaluation runner | Compare success rate, latency, and cost with a baseline |
| 6. Service | API, persistence, cancellation, and concurrency limits | Explain state ownership and request isolation |
| 7. Portfolio release | CI, installation instructions, demo, and design notes | Defend architecture and report measured limitations |

Detailed tasks for Stage 1 are tracked in `tasks/todo.md`. Break down later stages after reviewing the preceding checkpoint.

## Risks and Mitigations

| Risk | Mitigation |
| --- | --- |
| Copying code without understanding | Ask the learner to predict behavior and explain changes |
| Frameworks hiding the core mechanism | Implement the first loop directly in Python |
| Excessive infrastructure before useful behavior | Extend one working user path at a time |
| Unbounded execution or tool access | Explicit step limits and scoped capabilities |
| Impressive demos with unreliable behavior | Maintain failure cases and reproducible evaluations |

## Open Questions

- Weekly time available and desired interview timeline.
- API budget for DeepSeek, the selected initial provider.
- Which additional task domain should demonstrate the runtime beyond repository tools.

These questions do not block the first deterministic exercise.

## Updated Direction

Prompt and tool-registry injection are implemented and verified offline. The CLI assembles the current built-ins; the runtime does not perform discovery. The learner removed the proposed read-specific evaluation module. Future evaluation should separate case setup, execution, and grading. Next slices include session history, save/restore, cancellation and execution policy, followed by a generic evaluation runner. Preserve concrete task demonstrations while extending runtime interfaces only for demonstrated needs.

In-memory continuation after completed runs is implemented and verified offline. It preserves observations without sharing nested historical objects across turns. Interactive CLI sessions are implemented and verified offline; a learner-reported live smoke check confirmed conversational recall without tools and context removal after reset. Completed-run disk save/load and CLI integration are implemented and verified offline. A learner-reported live cross-process smoke check on 2026-10-12 confirmed recall of ORBIT-7391 after restart and absence of the code after reset and another restart.

Session history ordering and tool-result pairing are validated before saving or loading. All 117 offline tests pass for the current text/function-tool protocol.

The CLI now uses `run PROMPT` and `chat`, with shared budget/workspace options and configurable system prompts. All 120 offline tests pass. Evaluation work is paused at the learner's request.

Learner-reported live checks confirmed the run/chat interface, prompt configuration, read dispatch, conversational recall/reset, session restart, and invalid-argument rejection. Next, expose per-run tool selection without changing the agent loop. Evaluation remains paused.

Per-run CLI tool selection is implemented and verified offline. A selected registry supplies both model declarations and dispatcher lookup; empty selections are supported. All 127 tests pass. Evaluation remains paused.

Complete-turn history limits are implemented and verified offline. The configured limit includes the current turn, and persisted sessions store the trimmed history. All 134 offline tests pass. Token budgeting and summarization remain future work; evaluation remains paused.

Run limits are centralized in a strict immutable Pydantic model. CLI assembly validates the configuration once and passes it to the runtime and interactive loop. All 141 tests pass; evaluation remains paused.

Session persistence now validates structure through strict Pydantic models and protocol ordering through the existing state machine. Version-1 storage and optional provider fields are preserved. All 148 offline tests pass; evaluation remains paused.

Tool parameters now use Pydantic models as the shared source for declarations and runtime validation. Handlers consume validated objects and keep execution checks. Shared primitive constraints serve configuration, sessions, and tools. All 158 offline tests pass; evaluation remains paused.

Remaining raw nonblank-string checks share one cached Pydantic adapter. CLI control flow and edit-specific string semantics remain distinct. All 163 tests pass; evaluation remains paused.

The validation audit is complete. Shared adapters cover remaining CLI integers, raw tool JSON, and API-key presence; protocol and execution rules remain explicit. All 167 tests pass. Next core work can add explicit cancellation; evaluation remains paused.

Cooperative runtime cancellation is implemented and verified by 176 offline tests. Request-event ordering and pending tool feedback are preserved; active synchronous calls return before cancellation is observed. CLI integration is implemented and verified offline; evaluation remains paused.

The CLI now supports per-turn Ctrl+C cancellation with handler restoration and chat continuation. All 185 offline tests pass, including actual local SIGINT delivery with a fake model. Learner-provided terminal output on 2026-10-13 confirmed cancelled run completion with one model call, one tool attempt, and exit code 130; chat cancellation followed by a successful recall turn for VEGA-6284; second-interrupt handling during a model request; and idle-input interruption. Only the cancelled run exit code was explicitly printed in that transcript. These are smoke checks, not process-tree cleanup or reliability measurements.


## Bash Process Lifecycle

Each run copies ToolContext and supplies its cancellation event. Bash uses Popen with captured pipes and a separate POSIX session, checks cancellation before the monotonic deadline, and polls communicate at intervals of at most 0.1 seconds. Cancellation and timeouts clean the owned process group with SIGTERM and a one-second grace period before SIGKILL escalation. Output is collected and the direct process is reaped. Normal and cancelled observations include a cancelled boolean; total timeouts still map to tool_timeout. Unexpected exceptions trigger cleanup and propagate.

All 198 offline tests pass, including five tests with real local subprocesses: output/nonzero exits, parent-and-child cancellation, timeout cleanup, ignored-SIGTERM escalation, and an exited leader whose child retains the output pipes. Fixture PIDs disappear without emergency watchdog intervention. No provider requests were made. Cleanup does not cover descendants that leave the process group, and captured output remains buffered in memory before truncation.


## Model Response Tracing

Every successful model.generate return emits a model_response event after incrementing model_calls and before recording or classifying the assistant message. The event shares run_id and step with its model_request. elapsed_seconds measures only generate using perf_counter; callback time is excluded. prompt_tokens, completion_tokens, and total_tokens are copied from provider usage for that response. Missing usage is represented as null, and reported zero values remain zero. Values are not accumulated across requests or turns.

Pre-dispatch cancellation and model exceptions emit no response event. Incomplete responses still emit a response event. Response callbacks may request cancellation; assistant history and correlated pending-tool feedback are preserved, and incomplete-response classification retains precedence. CLI JSON serialization automatically includes the new event. AgentRun and version-1 session storage are unchanged.

All 206 offline tests pass, including usage mapping and immutability, timing boundaries, per-response counters, callback cancellation, exception behavior, incomplete-response priority, and CLI null serialization. No provider API requests were made. Product implementation remains learner-written; tests and documentation are maintained by the mentor.
