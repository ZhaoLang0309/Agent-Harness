# Agent Harness Task Checklist

Updated: 2026-10-27. Tasks retain their implementation-stage records and task IDs; follow dependencies and the current next step for new work. [x] means accepted and [ ] means outstanding. Completed tasks stay in place when new work is added.

Current foundation verification: 640 offline tests pass with none skipped, both in the checkout and from the source distribution against an independently installed rebuilt wheel. Five outside-checkout help commands and installed dependency consistency checks pass. P10a-P10c is committed as 73b4c68; I1 is committed as 5893fcc. F1 is accepted and consolidates the runtime/CLI alongside the requested Chinese planning outline and enterprise draft. Next: E1 top-level requirements review, then E2 logical architecture review and E3 training-slice planning. Enterprise feature implementation has not started. Remote CI and live provider behavior remain unverified. Evaluation remains paused.

## 1. Runtime Foundation

- [x] Implement a bounded synchronous agent loop behind the ChatModel protocol.
- [x] Record assistant tool calls and matching tool feedback before the next model request.
- [x] Dispatch multiple calls and serialize expected tool errors without repeating handlers.
- [x] Implement workspace file reading, exact-text editing, and Bash execution.
- [x] Preserve workspace path boundaries, atomic edit cleanup, and detected file-conflict feedback.
- [x] Enforce independent model-step and tool-call budgets, including whole-batch rejection.
- [x] Provide run/chat commands with caller-supplied prompts, workspace settings, and tool registries.
- [x] Select tools per command, including an explicitly empty selection.
- [x] Continue completed conversations with copied history and per-turn counters.
- [x] Support chat reset and completed-run session save/load across processes.
- [x] Validate history ordering and tool-result pairing while preserving version-1 session compatibility.
- [x] Trim history by complete turns without splitting tool exchanges.
- [x] Centralize strict immutable run limits and reusable primitive validation.
- [x] Use Pydantic models for session structure and tool arguments, including generated tool declarations.
- [x] Add cooperative runtime cancellation with correlated feedback for skipped tools.
- [x] Bridge CLI Ctrl+C to per-turn cancellation and restore the prior signal handler.
- [x] Clean up owned POSIX Bash process groups on cancellation and timeout, including SIGKILL escalation.

Validation: Accepted offline checks and learner-reported smoke checks are recorded in the [historical task log](archive/todo-through-2026-10-16.md). Smoke checks do not establish task success rates, recovery reliability, or production isolation.

## 2. Observability

- [x] Emit correlated lifecycle events with response latency and provider token usage.

    Validation: 206 offline tests at commit 0655f9a.

- [x] **P1 — Per-run usage.** Aggregate token usage, distinguish missing reports from reported zeroes, and retain compatible session metadata.

    Validation: 218 offline tests at commit 789567e.

- [x] **P2 — JSONL traces.** Append correlated events to an optional trace file with explicit closure and write-failure behavior.

    Dependency: P1. Validation: 236 offline tests at commit 4c64c8e.

## 3. Model Failure Recovery

- [x] **P3 — Model failures.** Classify provider errors, emit safe failure events, and preserve exception propagation and valid history.

    Dependency: P2. Validation: 259 offline tests at commit dc36e71.

- [x] **P4 — Model retries.** Add bounded retries, per-step attempts, capped backoff, and cancellation without repeating tool side effects.

    Dependency: P3. Validation: 288 offline tests at commit 96e0803. Usage, response/attempt counters, cancellation, and session compatibility agree.

## 4. Post-P4 Architecture Refactor

- [x] Separate orchestration, dispatch, model requests, history preparation, and run bookkeeping.
- [x] Separate CLI argument parsing and consolidate resource cleanup and result output.
- [x] Preserve public runtime imports, event semantics, and the session format through the refactor.
- [x] Verify the refactor with 288 offline tests and 11 focused comparisons against the pre-refactor loop.

Validation: Outcomes, histories, event payloads/order, usage, and request counts match in those comparisons after normalizing run IDs and elapsed time. No provider API requests were made. See [Architecture and review order](../docs/architecture.md).

## 5. Controlled Tool Execution

- [x] **P5a — Tool permission policy.** A caller-owned policy allows or denies a validated action before handler side effects, independently of prompts and event observers.

    Dependency: P4. Scope: permissions.py, dispatch.py, and optional per-run policy injection through run_agent().
    Validation: 311 offline tests pass. The mentor added 23 tests and adapted one dispatcher fixture. Checks cover immutable decisions, policy reasons, snapshot isolation, invalid-call bypass, falsey policies, invalid returns, exception propagation, cancellation, budget consumption, mixed batches, run isolation, and no repeated policy/tool calls during model retries. English contracts and architecture notes are updated. No provider API requests were made.

- [x] **P5b — CLI confirmation.** Show the concrete validated action and obtain an explicit allow/deny decision.

    Dependency: P5a. Scope: cli_permission.py, cli_args.py, and CLI policy assembly per turn.
    Validation: 345 offline tests pass, including 34 new CLI approval tests. Default ask requires stdin and stderr terminals; explicit allow/deny never reads confirmation input. Checks cover safe full request display, validated defaults, separate per-call decisions, POSIX byte reads and preserved typeahead, EOF, first/second SIGINT, input errors, trace separation, completed-session preservation, fresh turn state, and no repeated approval during model retries. Two legacy execution fixtures now explicitly select allow; the mocked CLI argument fixture includes the new mode. Contracts and architecture are updated. No provider API requests were made.

- [x] **P6 — Bounded Bash output.** Drain stdout/stderr while retaining only bounded output during execution.

    Dependency: P5b. Scope: process_output.py and tools/bash.py. The learner transcribed the engineering reference and corrected four reviewed issues; the mentor added tests and updated documentation.
    Validation: 371 offline tests pass on 2026-10-21, 26 more than the P5b checkpoint. Checks cover independent 20,000-character prefixes, UTF-8/newline decoding across chunks and EOF, selector/pipe closure, bounded allocation, large simultaneous output, continuous-output cancellation/timeouts, SIGKILL escalation, initialization/read failures, and original-exception propagation. The 11 real-subprocess tests finish without emergency watchdog intervention. Existing mocked fixtures now exercise the collector instead of communicate(). No provider API requests were made.

## 6. Context Management

- [x] **Shared validation foundation.** Centralize reusable field constraints, strict/frozen model policies, JSON object types, and raw boundary adapters before continuing P7a.

    Dependency: P6. Scope: validation.py, schema.py, and existing model/validator consumers. Domain-specific bounds and protocol checks remain local.
    Validation: 383 offline tests pass on 2026-10-21, including 12 new shared-validation checks. Tool declarations and model default/output snapshots match the pre-cleanup baseline. Existing error categories, session compatibility, provider extras, mutability/default policies, and callback contracts are preserved. P7a draft files are unchanged. See [Shared Types and Validation](../docs/validation.md). No provider API requests were made.

- [x] **P7a — Context accounting.** Measure input through an injectable estimator and enforce optional per-request input budgets.

    Dependencies: P1, P6, shared validation foundation. Scope: context.py, context_serialization.py, config.py, schema.py, event.py, and agent_loop.py. ContextEstimate reuses shared FrozenModel and primitive constraints. Python runtime configuration is available; CLI options and automatic compaction belong to P7b.
    Validation: 416 offline tests pass on 2026-10-21, including 33 new context tests; existing configuration snapshots include the new optional field. Checks cover strict estimates, UTF-8 serialization, deep-copy boundaries, invalid returns/errors, all enablement modes, inclusive budget boundaries, per-step remeasurement after tools, matching event step numbers, retry reuse, cancellation precedence, trimmed history/selected tools, preserved sessions, JSONL output, and separation from provider usage. The learner corrected the loop placement and event step issues. The initial JSON-byte heuristic is explicitly approximate; model-specific estimators can be injected. No provider API requests were made.

- [x] **P7b — Safe compaction.** Preserve system instructions and recent complete tool exchanges while compacting context, and expose context configuration through the CLI.

    Dependency: P7a. Scope: compaction.py, history_validation.py, history.py, config.py, event.py, agent_loop.py, session.py, cli_args.py, and cli.py. Compaction removes only whole oldest completed turns; system instructions, the entire current turn, and the configured recent completed turns are protected. CLI context options reach the validated runtime configuration.
    Validation: 446 offline tests pass on 2026-10-26, including 30 new compaction checks. Tests cover request boundaries and tool pairing, copied histories, zero/recent retention, minimal deletion, protected turns, no-fit rollback, estimator errors, cancellation before and after commit, event ordering/serialization, retry reuse, unchanged provider usage accounting, version-1 session round trips, and CLI budget propagation/configuration errors. Tests now import the public history validator instead of requiring the removed private helper; configuration and CLI fixtures match the new interfaces. Existing permission, output-capture, and session checks remain passing. No provider API requests were made. No Git commit was created for this acceptance.

## 7. First Usable CLI Release

- [x] **Post-P7b cleanup.** Extract per-step context preparation, merge duplicate estimation/event paths, simplify whole-turn candidate construction and history splitting, and remove the unused empty CLI-limits scaffold.

    Dependency: P7b (commit 23040d0). Validation: 446 offline tests still pass with none skipped on 2026-10-26. The estimator patch target follows its new owner; behavior assertions are unchanged. Refactor changes remain uncommitted for learner review in VS Code. No provider API requests were made.

- [x] **P8 — Package and document the CLI.** Provide installation, CI, and reproducible demonstrations in two task domains.

    Dependency: P7b and the reviewed cleanup. Scope: pyproject.toml, .env.example, MANIFEST.in, examples/prepare_demo.py, .github/workflows/ci.yml, tests/test_cli_release.py, README, and docs/cli-release.md. The installed command points directly to cli.main. Fixed fixtures cover repository editing and CSV analysis; source packaging includes the generator required by release tests. The existing lock file remains valid. No new core runtime feature was added.
    Validation: 457 offline tests pass without skips on 2026-10-26, including 11 release checks. Both workflows use fake model responses with real tool execution and artifact checks; no provider API was called. A newly built source archive includes fixtures, tests, docs, lock file, and the environment template, and excludes local credentials/configuration. A wheel rebuilt from that archive installs into a fresh non-editable environment with locked dependencies; all 457 tests from the extracted archive pass against that installation. Four outside-checkout CLI/module help commands, both fixture generation commands, and dependency consistency checks pass. CI is configured and corresponding steps were checked locally; remote Actions execution and live provider demonstrations were not performed. English usage/validation docs are updated. No package, release tag, or Git commit was created.

## 8. Async and Streaming

- [x] **P9a — Async ownership.** Introduce cancellable model/tool interfaces while retaining the working sync path during migration.

    Dependency: P8 and the context-preparation refactor, committed as d3157ef. Ordered scope: (1) add AsyncChatModel beside ChatModel and move provider error classification to providers/errors.py; (2) transcribe async_support.py for native-operation cancellation and owned synchronous-worker cleanup; (3) transcribe providers/async_deepseek.py; (4) implement async_model_call.py with bounded async retries; (5) transcribe async_dispatch.py to bridge existing synchronous tools/policies without a second registry; (6) implement async_agent_loop.py with the existing limits, history, context preparation, counters, events, and result model; (7) mentor adds offline async ownership tests and updates contracts. Core logic is learner-owned; complete engineering references are supplied in chat. This slice exposes a Python async API; the existing CLI remains synchronous. Streaming and native async tool registration are separate work.
    Validation: 495 offline tests pass without skips on 2026-10-26, including 38 new async tests. The learner corrected coroutine-factory/signal arguments, awaited backoff, external-cancellation signal propagation, and the async model annotation. Checks cover request/worker cleanup, repeated cancellation, concurrent/default-signal isolation, shared-client ownership, actual request/retry/dispatch integration, no repeated tools/policies/compaction, usage and error races, and normalized sync/async parity. Two real Bash tests reap parent/child process groups for cooperative and external cancellation without watchdog intervention. Cooperative cancellation returns a cancelled AgentRun; external Task.cancel propagates CancelledError after cleanup without a normal finished event. All 495 tests also pass from the source archive against a wheel rebuilt and installed in a fresh environment; async imports, CLI help, and dependency checks pass. Synchronous estimators/observers remain short event-loop callbacks; synchronous policies/tools run in an owned worker, and noncooperative tools can delay cancellation. English contracts and ownership documentation are updated. No provider API was called, remote CI was not run, and no Git commit was created. See [Async Runtime](../docs/async-runtime.md).

- [x] **P9b — Streamed responses.** Assemble text and tool arguments incrementally.

    Dependency: P9a, committed as 1459b01. Scope: AsyncStreamingChatModel, stream_types.py, stream_assembly.py, stream_response.py, the async SDK adapter, request retries, and run_agent_async. At the learner's explicit request the mentor implemented the remaining product code directly, preserving the learner's interface/transport draft. stream=False remains the default; on_text_delta is a separate provisional presentation callback outside AgentEvent/JSONL. The CLI remains synchronous; result/session schemas are unchanged.
    Validation: 551 offline tests pass without skips on 2026-10-26, including 56 new streaming checks (18 assembly, 28 runtime, 10 transport). Checks cover interleaved tool/name/argument fragments, safe malformed-response errors, terminal/usage-only statistics, no tool dispatch before EOF/close, pre-payload retry versus post-payload no-replay, observer-origin errors, partial-state/session preservation, shared-client stream isolation, and normalized complete/stream parity. A newly added await_cleanup helper shields/join asynchronous close when cancellation arrives during normal stream exit; read/close/repeated cancellation tests pass. Streaming tests also pass with RuntimeWarning treated as an error. All 551 tests pass from the source archive against a rebuilt, freshly installed wheel; stream imports, CLI help, and dependency checks pass. No real provider API or remote CI was called, no Git commit was created, and .codex/config.toml was preserved. See [Streamed Responses](../docs/streaming.md).

## 9. MCP and Reusable Instructions

- [x] **P10a — MCP integration.** Connect, discover, invoke, and close one local stdio MCP server.

    Dependency: P9a/P9b. Scope: native async tool types/dispatch, shared preparation/error helpers, json_schema.py, mcp_client.py, locked SDK dependencies, examples/mcp_server.py, and offline tests. Direct mentor implementation was explicitly authorized. The existing registry accepts native async handlers; remote schemas reuse ToolArguments through a noncoercing JSON Schema adapter. Connection scopes stay in one owner task; namespaces, pagination, collisions, request deadlines, bounded feedback, and deterministic closure are explicit. No tool retries or implicit reconnects are added.
    Validation: 590 offline tests pass, including 5 native async and 16 MCP tests. Actual local subprocess tests cover discovery/calls, approval/validation rejection, tool errors, timeout, disconnect, cancellation followed by reuse, repeated external cancellation, and OS-level process-reaping assertions. Mocked boundaries cover pagination, repeated cursors, collisions, invalid names/output, startup cancellation, config validation, and output bounds. The supplied registry remains unchanged. Remote execution outcomes after cancellation remain unknown; HTTP/OAuth and stronger server isolation are deferred. No model API was called.

- [x] **P10b — Instruction loading.** Define explicit loading paths, precedence, and reference resolution.

    Dependency: P10a. Scope: instructions.py and shared CLI assembly. Only caller-selected workspace files load, in explicit order; base prompt takes precedence, later files override earlier files on conflicts. Relative references remain literal and are relative to the containing file when explicitly read. No automatic reference expansion, ancestor discovery, or command evaluation occurs.
    Validation: 8 new offline loader tests cover ordered composition, workspace/symlink boundaries, duplicate/missing/blank files, invalid UTF-8, aggregate byte limits, and literal references/commands. Both sync and async CLI use the loader before constructing clients. Session prompt matching includes loaded instruction text. This prompt guidance does not replace code-enforced permissions.

- [x] **P10c — Async CLI integration.** Expose async, streaming, MCP configuration, and instruction-file selection through the installed command.

    Dependencies: P9b, P10a/P10b. Scope: cli_args.py, cli.py, cli_async.py, and CLI tests. --async opts in; --stream and --mcp-config imply async execution. Tool selection follows MCP discovery. The CLI owns model/connection/writer closure; completed-session persistence and default sync behavior remain shared.
    Validation: 10 new offline CLI checks cover complete/actual streamed output, no duplicate final answer, partial-stream failure, local MCP tool feedback, instruction/config startup failure, session reset/save, first/second SIGINT, restored signal handlers, and model closure. The existing mocked CLI namespace was updated to the current interface; no product compatibility shim was added. See [Tool Integrations and Explicit Instructions](../docs/tool-integrations.md).

## 10. Delegation and Optional Service

- [ ] **P11 — Bounded delegation.** Run a child task with isolated history and shared aggregate execution limits.

    Dependencies: P9b, P10a, and the E1-E3 requirements/design gates. Conditional scope: demonstrate a need for delegation before defining a child-run controller. It is not the next milestone after the runtime foundation.
    Acceptance when activated: compare the value of delegation with single-agent handling; cancellation reaches the child, child work consumes parent budgets, and delegation cannot bypass authority or execution limits. No child interface is fixed at this planning stage.

- [ ] **P12 — Isolated run service (optional).** Provide owned sessions, authentication, admission limits, streamed events, and disconnect cancellation.

    Dependencies: P9b and E1-E3; later implementation needs a reviewed application slice and workload. P11 is not a prerequisite. Future scope includes isolated sessions/cases, authentication, admission control, cancellation, degradation, low-overhead observation, and capacity measurement; deployment choices remain open.
    Acceptance when activated: users cannot mix state or events, ownership and disconnect behavior are explicit, and workload-based measurements show limits and failure behavior. Async support alone is not capacity evidence. Start only for a concrete service requirement, not as a generic infrastructure exercise.

## 11. Evaluation and Deferred Follow-ups

- [ ] **P13 — Generic evaluation (paused).** Version multi-domain cases and separate setup, execution, and grading.

    Resume condition: Explicit learner request. Requirements/design may describe future effectiveness criteria, but do not resume evaluation implementation or real-model runs. Once resumed, representative enterprise cases can join the versioned setup/execution/grading scope.
    Validation: Reproducible baselines support measured claims. Include real-model conflict recovery when resumed; the earlier read-specific module remains superseded.

- [ ] **Stronger edit concurrency (deferred).** Address the race between the final file check and replacement.

    Resume condition: A concrete requirement for stronger concurrency guarantees.

- [ ] **Historical coverage follow-up (deferred).** Audit the earlier request for additional incomplete-response, multi-tool, and expected-error tests.

    Resume condition: A targeted coverage review. Existing tests cover these behaviors, but stale unchecked teaching items are not automatically marked complete.

- [ ] **Historical teaching exercises (deferred).** Revisit arithmetic fake-tool exercises and explanation checkpoints.

    Resume condition: Learner interest. Original unchecked items remain in the archive.

## 12. Interview-Focused Agent Practice

- [x] **I1 — Tool-use recovery drill.** Reproduce invalid arguments, denied access, execution failure, partial model output, and uncertain side effects; implement optional bounded model-directed tool recovery.

    Dependencies: P9b, P10a-P10c (committed as 73b4c68). At the learner's explicit request the mentor implemented I1 directly. Scope: tool_recovery.py, trusted retry_safe tool metadata, shared sync/async dispatch feedback, runtime/CLI integration, recovery events/termination reasons, and examples/recovery_drill.py. Recovery is opt-in; model-directed repairs consume a per-run allowance, denial/uncertain failures stop, and identical validated successful non-retry-safe actions are blocked. Read-only observations can be explicitly retry-safe. No tool execution loop or automatic permission escalation is introduced.
    Validation: 630 offline tests pass, including 40 new checks across sync, async, CLI, seven scripted drill scenarios, and an actual local MCP disconnect. Coverage includes normalized/defaulted keys, handler mutation, mixed-batch pairing, separate model/step/tool/recovery budgets, safe versus uncertain failures, event order/thread ownership, cancellation cleanup, concurrent/run/session isolation, partial-stream nonexecution, and preserved completed CLI sessions. Default behavior remains covered. The ledger is per invocation and exact validated action, not durable or semantic exactly-once execution. No real model API or Git commit was created during acceptance; the changes were subsequently committed as 5893fcc. See [Bounded Tool Recovery](../docs/tool-recovery.md). Further application work now waits for E1-E3.

- [x] **F1 — Consolidate the reusable foundation and global planning outline.** Prepare the existing Harness for application composition and provide the requested Chinese overview.

    Dependency: I1 and the learner's explicit foundation-refactor request. Scope: shared RunController transitions, per-run structural registry snapshots and validated metadata, public package exports and module entry point, common CLI output/completed-session ownership, direct python-dotenv dependency, installed-wheel CI coverage, and [the Chinese outline](../docs/roadmap.zh-CN.md). Existing enterprise planning edits are preserved. Useful runtime capabilities remain; no enterprise module or generic workflow engine is implemented.
    Validation: 640 offline tests pass without skips, including 10 new foundation checks. Tests targeting moved private CLI owners are updated without compatibility aliases. The full suite passes from the source archive against its rebuilt wheel in an independent non-editable environment. Five outside-checkout help commands and dependency consistency checks pass; CI now encodes the source-rebuild/installed-test path, but remote Actions execution remains unverified. Completed [x] records are preserved, and English/Chinese planning links are checked. No real model API or Git commit was made; .codex/config.toml remains unchanged. See [Foundation Consolidation](../docs/foundation-refactor.md).

- [ ] **I2 — Retrieval and grounded answers.** Add a small local corpus and a retrieval tool, then implement chunking/ranking and evidence selection with stable source references.

    Dependencies: I1 and E1-E3. Reframe the original retrieval exercise around reviewed enterprise information needs, with access scope, provenance, applicability, freshness, and context selection. The learner leads requirements, retrieval/evidence strategy, tradeoffs, and acceptance; the AI Agent implements and tests the confirmed design, reusing mature components where appropriate.
    Acceptance when assigned: evidence and citations are verifiable, missing/conflicting evidence is handled, access boundaries are preserved, and retrieved content remains data. Detailed cases and implementation scope follow design review; no corpus, embedding provider, vector store, or ranking implementation is preselected.

- [ ] **I3 — Memory decisions.** Separate per-run working context from persistent memory and implement explicit write/read/eviction rules.

    Dependencies: E1-E3 and the information requirements clarified with I2 where relevant. First justify reusable memory separately from conversation context, continuing case state, and authoritative business facts.
    Acceptance when assigned: write/read/expiry decisions have a business purpose; isolation, provenance, stale/conflicting information, and cancellation are testable. No persistence format or storage technology is fixed; a memory subsystem is not added merely to cover a checklist.

- [ ] **I4 — Run diagnosis drill.** Explain one trace end to end and identify a concrete cost, latency, or reliability issue with evidence.

    Dependencies: I1 and the requirements/design gates for new enterprise observations. Reuse existing usage/events and deterministic cases, then diagnose an agreed application behavior as it is implemented.
    Acceptance when assigned: distinguish usage from estimates, attempts from completed steps, and local correctness from effectiveness or capacity. New observations have a defined purpose and overhead boundary. Broader evaluation remains paused; service capacity stays under P12 and delegation stays under P11.

## 13. Enterprise Requirements and Logical Design

- [x] **E0 — Record the top-level draft.** Capture the enterprise internal service assistant direction without selecting a detailed first workflow.

    Dependency: the accepted top-level discussion and the learner's documentation-only request. Scope: [requirements and architecture draft](../docs/enterprise-service-assistant.md), plan, checklist, and navigation links.
    Validation: business goals, core concepts, logical module responsibilities, information flow, extension points, and Harness reuse/gaps are recorded in English. All users are employees with distinct responsibilities and authority. IT services and onboarding remain abstraction checks; no employee-only/HR-only MVP, business workflow, API contract, database, or technology is fixed. Recording this draft does not complete E1/E2 or authorize implementation.

- [ ] **E1 — Review top-level requirements.** Establish the product boundary and observable outcomes before choosing a business implementation slice.

    Dependency: E0. Scope: employee needs, supported outcome categories, actor/subject/authority distinctions, sources of truth, continuity expectations, exception obligations, and qualitative quality goals.
    Acceptance: goals and exclusions are coherent; completion, submission, approval, unknown outcomes, and handoff have distinct meanings; assumptions and open questions are explicit. Keep this review above detailed workflows, interfaces, databases, and implementation assignments.

- [ ] **E2 — Review logical architecture.** Validate responsibilities, information ownership, flow, and extension boundaries against E1.

    Dependency: E1. Acceptance: distinguish conversations, cases, per-run state, and external business records; show where knowledge, memory, planning, authorization, execution, and verification cooperate; demonstrate how contrasting services can share mechanisms while retaining their rules. Separate implemented Harness behavior from target application capabilities. No package, API, storage, framework, or deployment commitment is required.

- [ ] **E3 — Plan the first workplace training slice.** After requirements/design review, choose one complete observable behavior and its evidence.

    Dependencies: E1 and E2. Acceptance: a later assignment connects a business need to learner-led requirements/design and acceptance, AI-led development/testing, and traceable evidence. Each module follows the engineering loop while delivery slices verify complete cross-module behavior. Reuse the Harness and mature components where justified. Only at that later stage define concrete cases, files/helpers, and implementation order. This item is planning work, not permission to start development or resume P13.

## 14. Planned Enterprise Application Capabilities

These are capability placeholders to refine after E1-E3, not settled designs or an implementation queue. I2, I3, I4, P11, P12, and P13 retain their single checklist entries above.

- [ ] **E4 — Need understanding, service routing, and handling plans.** Interpret goals and constraints, clarify gaps, identify supported services, and propose evidence-based approaches.

    Dependencies: E1-E3. Acceptance to refine later: ambiguity and unsupported needs are handled explicitly, plans respect business constraints, and confirmation/verification needs are visible. Separate deterministic rules from model judgments; no intent taxonomy or planner interface is fixed now.

- [ ] **E5 — Continuing cases and workflow coordination.** Coordinate clarification, execution, external waits, handoff, and resumption while retaining observed results.

    Dependencies: E1-E3; later prerequisites follow the chosen slice. Acceptance to refine later: the correct matter survives across conversations/runs, prior results remain traceable, and cancellation or resumption does not falsely imply business completion or repeat completed actions. No state machine, persistence schema, or generic workflow engine is selected.

- [ ] **E6 — Service capabilities, business integration, and authority.** Connect service-specific rules and operations to shared execution and governance.

    Dependencies: E1-E3; later prerequisites follow the chosen slice. Acceptance to refine later: actor and affected subject remain distinct, permitted information/actions are enforced, confirmation and approval are separate, and actual outcomes can be reconciled. Retain a logical extension approach; do not predefine adapters, API contracts, or storage.

## Maintenance

Keep each task in its implementation stage and change its checkbox on acceptance; do not duplicate it in a separate completed list, evidence table, or backlog. Attach dependencies and validation to the same item. Counts above describe their historical checkpoints, not separate claims about the current tree.

Before implementation, review learner-led requirements and design, then provide the AI Agent's concrete assignment in chat: exact files, helper signatures, event/counter semantics, and acceptance cases. The AI Agent owns implementation/testing; the learner owns design decisions and acceptance. Future scopes above are planning hints, not settled interfaces. Use [plan.md](plan.md) for collaboration rules, [schemas.md](../docs/schemas.md) for contracts, and the [archive](archive/todo-through-2026-10-16.md) for detailed history. Preserve .codex/config.toml outside commits unless the learner requests otherwise.
