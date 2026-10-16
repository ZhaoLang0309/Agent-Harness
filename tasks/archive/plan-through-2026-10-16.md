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

As of 2026-10-16, P4 is accepted with 288 passing offline tests. The runtime supports validated tool dispatch, configurable prompts and registries, step/tool budgets, complete-turn history trimming, version-1 session persistence, run/chat CLI commands, lifecycle events, cooperative cancellation, POSIX Bash process-group cleanup, per-response latency/token tracing, per-run usage aggregation, optional JSONL traces, classified model failure events, and opt-in bounded retries with cancellable backoff. The learner also supplied live provider smoke checks for file inspection/editing, session recall/reset, and CLI interruption. These do not establish general task success rates or production isolation.

The model-response tracing checkpoint is committed as 0655f9a, per-run usage aggregation as 789567e, JSONL trace persistence as 4c64c8e, and P3 model failures as dc36e71. P4 is learner-written, reviewed, and verified offline. Failed attempts emit correlated events without fabricated responses, history messages, or usage. Runtime retries default to zero; callers may enable up to ten extra attempts per step for retryable ModelError instances. Retry events and per-step attempt numbers distinguish requests from successful responses, while model_calls and version-1 session storage retain their existing meaning. SDK retries remain disabled. Next assignment: P5a, tool permission policy before dispatch. No provider API requests were made. Evaluation remains explicitly paused. This plan extends the same ongoing project and preserves existing unfinished task records.

## Architecture Decisions

- Keep orchestration in `agent_loop.py`; isolate tool dispatch, model request attempts, history preparation, and run bookkeeping in `dispatch.py`, `model_call.py`, `history.py`, and `run_state.py`. CLI arguments live in `cli_args.py`, while `cli.py` owns resource assembly and command execution. The post-P4 refactor preserves existing behavior and public runtime imports; see `docs/architecture.md`.
- Start with a deterministic fake model to isolate orchestration from API setup.
- Add a real model through a small adapter after the loop works.
- Use explicit messages, tool calls, tool results, and termination reasons.
- Use OpenAI SDK types for Chat Completions messages and project-owned types for tool-result payloads. Keep callable interfaces beside their execution context; see `docs/schemas.md`.
- Begin with synchronous execution and a command-line interface.
- Add abstractions only when concrete requirements justify them.
- Begin with inspection tasks. The local Bash runner is unrestricted; add execution isolation and permission controls before treating it as a production-safe environment.
- Keep evaluation paused until the learner requests resumption. Continue focused correctness tests and manual demonstrations throughout development.

## Roadmap

This table is the active ordering; later checkpoint notes below are historical records. Stages are feature milestones rather than fixed calendar promises. Each stage is split into complete, reviewable behaviors in tasks/todo.md. Finish a usable CLI release before optional service work.

| Order | Stage | Deliverables | Learning focus | Acceptance evidence | Priority |
| --- | --- | --- | --- | --- | --- |
| 1 | Run observability | Per-run usage summary; optional JSONL trace files | Aggregation, unknown data, lifecycle ownership | Summary matches response events; missing usage stays distinguishable; traces correlate across turns | Next |
| 2 | Failure recovery | Provider failure events; classified model retries with backoff and cancellation | Transient versus permanent failure, retry budgets, side effects | Temporary failures recover within limits; permanent failures do not retry; tools are never repeated by model-request retries | Core |
| 3 | Controlled tool execution | Allow/deny policy before dispatch; CLI confirmation; bounded Bash capture | Policy hooks, input boundaries, resource ownership | Denied tools cause no side effects and retain result pairing; large output remains bounded during capture | Core |
| 4 | Context management | Size accounting; explicit compaction with preserved recent tool exchanges | Context limits, memory versus transcript, summary drift | Long sessions fit configured limits; compaction failure preserves history; summaries do not split pending tool exchanges | Core |
| 5 | First usable CLI release | Packaging, CI, installation walkthrough, demos, design notes | Reproducibility, distribution, honest project claims | Fresh installation works; offline checks run in CI; two concrete workflows have reproducible demonstrations | Core milestone |
| 6 | Async and streaming | Async model interface; cancellable requests; streamed text and tool-call assembly | asyncio ownership, partial responses, backpressure | Cancellation cleans owned tasks; incomplete tool arguments never execute; final history remains valid | Advanced |
| 7 | MCP and reusable instructions | MCP tool adapter and connection lifecycle; explicit instruction loading | External tool contracts, discovery, trust boundaries | One MCP server completes a real tool round trip; name conflicts and disconnections fail predictably; instruction precedence is documented | Advanced |
| 8 | Delegated agents | Bounded child-agent tool with isolated state and propagated cancellation | Task delegation, parent/child budgets, coordination | A delegation uses isolated history; child work is counted against parent limits; cancellation stops owned child work | Advanced |
| 9 | Optional service interface | Run API, streamed events, session ownership and concurrency limits | Request isolation, persistence, admission control | Concurrent requests cannot mix histories or events; disconnect behavior and access control are explicit | Optional |
| 10 | Reproducible evaluation | Versioned cases, graders, baseline and latency/usage reporting | Experimental design, regression evidence | Repeated measurements support documented claims across multiple task domains | Paused; resume only on learner request |

Dependencies: stages 1-4 support the first release. Async ownership precedes streaming and long-lived MCP connections. Delegation depends on reliable cancellation and execution limits. Service work depends on async execution and explicit ownership. Evaluation remains paused regardless of progress in other stages.

The learner implements core behavior; the mentor supplies complete boilerplate files, writes/runs tests, and maintains English documentation. Each exercise states all files and helpers upfront. Do not introduce a UI, distributed queue, vector database, or framework merely to fill the roadmap; add them only when a concrete product behavior needs them.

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


## Per-Run Usage Aggregation

RunUsage is a strict immutable Pydantic model. Token fields sum only reported provider usage for the current run; reported_calls and missing_calls make coverage explicit. A reported zero counts as available usage, while absent usage increases only missing_calls. Accumulation is independent of event observers and resets on each run rather than inheriting previous-session totals.

Every normal termination path, including pre-start cancellation, returns a usage snapshot. RunFinishedEvent carries that same snapshot. The CLI prints reported token totals and reported-call coverage, converts nested RunUsage to a JSON object for finished events, and displays unavailable for legacy records with usage=None.

Version-1 sessions optionally store usage. Missing or null usage loads as None; new statistics round-trip through the shared model. Present usage must have reported_calls + missing_calls equal to model_calls. Invalid snapshots are rejected before replacing an existing session file.

All 218 offline tests pass, covering strict fields, immutable accumulation, normal and cancelled exits, observer-free statistics, session restart/reset, legacy files, count validation, and CLI serialization. No provider requests were made. Tests and documentation are mentor-maintained; product code remains learner-written.
