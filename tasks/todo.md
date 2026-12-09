# Agent Harness Task Checklist

Updated: 2026-10-29. Tasks retain their implementation-stage records and task IDs; follow dependencies and the current next step for new work. [x] means accepted and [ ] means outstanding. Completed tasks stay in place when new work is added.

Foundation verification (F1 checkpoint): 640 offline tests passed with none skipped, both in the checkout and from the source distribution against an independently installed rebuilt wheel. Five outside-checkout help commands and installed dependency consistency checks passed. P10a-P10c is committed as 73b4c68; I1 is committed as 5893fcc; F1 is committed as 101523f. E1/E2 reference-application reviews were accepted on 2026-10-28. E1a core requirements and seven supplements were accepted on 2026-10-28. E2a logical architecture was accepted on 2026-10-29. Current work: the learner explicitly resumed one local Chinese RAG requirement after the UI commit. Four official GDUT policy/procedure/FAQ pages are selected as the primary source bundle; initial question specifications are documented. CMRC is auxiliary. R1 is implemented: 33 GDUT evidence units, BM25S/jieba, transient request evidence and browser source cards. Offline verification is recorded under I2; real model effectiveness is unverified. UI4 retains its separate experience-review record. The accepted two-phase route puts UI delivery first and defers E3 RAG/context selection, memory and complex workflows; the long-term three-layer positioning remains. Layer 1 includes RAG, context, memory and workflow; Layer 2 adds functional/business plugins; Layer 3 is enterprise adaptation. Core implementation beyond the existing runtime has not started. Documentation changes are not new runtime verification. Remote CI and live provider behavior remain unverified. Evaluation remains paused.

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

- [ ] **P12 — Isolated run service (local slice complete; deployment follow-up deferred).** Extend the local admission and isolation model when a concrete deployment workload is available.

    Dependencies: P9b and E1-E3. Resume when a representative read backend, deployment topology, workload mix, and latency and availability targets are available. Review production identity and ownership, overload behavior, cancellation and recovery against that deployment. Review event streaming or disconnect-driven cancellation only if the deployment requires either behavior.
    Acceptance when resumed: measure latency, business outcomes, rejection rates and recovery under the representative workload. Use the results to set admission capacity and document its scope.

    - [x] **First slice — Concurrent read-only runs.** Bind local tokens to individual employees, admit two shared runs with one per employee, and release slots after cancellation cleanup. CC-01 through CC-04 passed offline and three identities passed Chrome acceptance. Browser disconnect and timeout recovery passed, and all 16 repeated mixed-load waves returned every slot. See the [implementation and acceptance record](../docs/p12-concurrent-read-runs.md).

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

- [x] **I2 — Integrated core RAG and grounded answers.** Select and integrate a mature solution with default context composition, stable evidence references and a replaceable source boundary.

    Scheduling: active requirements/design for one local Chinese grounded-answer slice, explicitly authorized after the UI commit. See [document profile and validation sources](../docs/rag-local-baseline.md). Accepted progression: R0 material/cases -> R1 diagnosable end-to-end baseline -> R2 retrieval -> R3 answer reliability -> R4 scale/operation. R0 local source preparation is complete (four user-local snapshots, hashes and link-discrepancy warnings). R1 design accepted: structural evidence units, BM25S/jieba search mode, transient reference integration and browser citations/source views. The learner explicitly assigned implementation, now delivered for review. Settings and versions are recorded in the slice document. Broader RAG/platform work remains deferred.
    Validation: 681 offline Python tests pass without skips in the checkout and against a source-rebuilt wheel in an independent environment. Real retrieval admits all required B1-B9 evidence; B10 generated-answer quality is not evaluated. Browser checks cover sources, refresh, empty retrieval, isolation, cancellation and responsive layouts. Injection fixtures verify that knowledge-mode tools remain unavailable; they do not prove model resistance. No real model API or Git commit was made. I2 remains open for learner review and further agreed needs.
    R1 audit / R2a (2026-10-30): fixed an externally cancelled retrieval retaining the retrieving status, with a reproducing regression assertion. Delivered 25 fixed development queries and rank/recall/budget diagnostics; 21 answerable cases have complete evidence in 20/21 contexts, with P02 required clauses at ranks 13/25. All B1-B9 remain covered. The expanded suite has 687 passing offline tests in the checkout and against a source-rebuilt installed wheel. R2b's experiment contract is now accepted: BGE-M3 dense candidate, M4/16 GB local limits (4 GiB peak memory, warm batch-1 p95 <=500 ms), separate Chinese/cross-language/exact-string tests and retained BM25. New groups and model/dependencies are not prepared; the candidate is not a production default. P13 stays paused; no real model API or Git commit.
    R2b is complete as a controlled local experiment; see the checked delivery record below. Overall I2 remains open and production retrieval remains BM25.
    Dependencies: I1, E1/E2 reference baselines, E1a/E2a supplements and E3. RAG/context is Layer 1 core scope. Analyze representative knowledge/query needs before selecting reusable frameworks/products and configuring their supported behavior. The learner owns requirements, integration strategy, tradeoffs and acceptance; the AI Agent implements/tests an assigned slice. No custom retrieval algorithm or general pipeline research is required.
    Acceptance when assigned: evidence and citations are verifiable, missing/conflicting evidence is handled, access boundaries are preserved, and retrieved content remains data. CMRC2018/local cases remain auxiliary. The selected four-page GDUT bundle exercises hosting-policy clauses, VPN platform/authentication branches and recovery FAQs; ten initial question specifications include insufficient evidence. Table-specific validation is deferred. Whole-paragraph splitting is not selected; reviewed structural units and BM25S/jieba are accepted for R1, with a rebuilt local in-memory index and no embedding/reranker/vector service.

    Post-UI4 review (2026-11-11): the local MLX replay matched all four ordered evidence stages for all 68 frozen questions. Required evidence remains complete for 59/59 answerable questions and admitted-context nDCG@8 remains 0.9151. Preparation p95 is 2.800 s versus the proposed 2-second target. Reranking contributes 91.0% of summed preparation time and is the next performance slice. The saved user-run mobile VPN answer was checked against both citations. I2 remains open for the performance slice and broader answer-quality evidence. See [the I2 review](../docs/rag-baseline-pipeline.md#i2-review-after-ui4).

    Reranking experiment: bounded length-grouped batching retained required evidence for 59/59 questions, changed the evidence order for 33/68 questions and reduced admitted-context nDCG@8 to 0.9125. The measured preparation p95 was 7.996 s. Retrieval also slowed in the same run, which limits attribution of the latency change. The candidate was reverted. See [the I2 review](../docs/rag-baseline-pipeline.md#i2-review-after-ui4).

    Paired replay: four representative questions passed the short stability gate. The 68-question replay gave preparation p95 of 2.485 s for single-pair scoring and 2.147 s for batching. Batching was faster on 57 questions. The earlier continuous slowdown did not recur. The evidence-order change reproduced for 33 questions and admitted-context nDCG@8 remained 0.9125 for batching. The production path retains single-pair scoring.

    Next I2 slice: evaluate a maintained local reranking backend through the existing scorer interface. Start with llama.cpp and its documented Qwen3-Reranker-0.6B GGUF deployment. Compare it with the current MLX baseline on identical candidates and the frozen corpus. Check required evidence, ranking quality, warm preparation p95, memory and operational cost before adoption. Keep the current backend as the reference. See [llama.cpp serving documentation](https://github.com/ggml-org/llama-pages/blob/master/src/docs/serve.md#beyond-chat-embeddings-reranking-multimodal).

    Maintained backend comparison: llama.cpp 0.9.0 and the verified Qwen3-Reranker Q8_0 GGUF passed the B2/MX04 short stability check. The 68-query fixed-candidate replay retained 59/59 required-evidence sets and improved nDCG@8 to 0.9271. Reranking and packing p95 rose from 1.666 s to 1.755 s and sampled process RSS rose from 687 MiB to 1,649 MiB. MLX remains the default. See [the comparison](../docs/rag-baseline-pipeline.md#maintained-local-reranker-comparison).

    BGE alternative: llama.cpp with the verified BGE reranker v2 M3 Q4_K_M GGUF passed the representative short run. On the 68 fixed candidates, rerank-and-pack p95 fell from 1.666 s to 1.055 s, sampled reranker RSS fell from 687 MiB to 629 MiB, required evidence stayed complete at 59/59, and nDCG@8 reached 0.9177. Relevant recall was 0.9633 versus 0.9661. The next check is full preparation with live local retrieval and service integration before changing the default.

    Full-preparation replay: BGE passed the warm 2-second p95 target at 1.072 s and retained complete required evidence on 59/59 queries. The two variants produced identical ordered pre-rerank candidates. Peak simultaneous sampled process RSS was 2.35 GiB for the Python process plus BGE server versus 2.19 GiB for MLX. The sequential runs had different retrieval timings. Follow up with a selectable backend and service lifecycle checks before a default decision.

    Optional backend integration: the UI now supports `--reranker bge` with the verified GGUF, a managed loopback process, cancellable HTTP, and a separate evidence identity. Browser regression, SIGTERM process cleanup, and persistence after a simulated child crash passed in offline demo mode. BGE is now the default for the full local pipeline. The setup command prepares the embedding and BGE GGUF; the MLX reranker remains a developer migration and benchmark option. See [local BGE runtime](../docs/rag-baseline-pipeline.md#local-bge-runtime).

    Authorized live acceptance (2026-11-11): B2 and B8 passed source review. B10 failed with answer-level `invalid_field_values` after one lookup. All three turns persisted and were visible after reload. The exact invalid field combination was not captured. I2 remains open pending the insufficient-evidence output fix and retest. See [representative answer acceptance](../docs/rag-baseline-pipeline.md#representative-answer-acceptance).

    B10 follow-up: added specific field consistency codes and an explicit insufficient-evidence example. A scripted B10 run with related search results completes and restores the saved answer. The authorized live B10 retest passed with the same corpus and default BGE configuration. The completed turn stated that the policy did not specify a processing time, and the saved answer and evidence gap were visible after UI restart. Together with B2 and B8, this closes the three-case I2 acceptance gate.

- [x] **I2-R2b — Frozen local BGE-M3 comparison.** Measure language-specific retrieval, exact identifiers and local resource limits before considering promotion.

    Delivered on 2026-10-30: froze 31 new queries before candidate rankings; implemented the CPU-FP32 dense adapter and isolated offline experiment runner. Fixed the context-mode command rewrite by disabling only its six user-level hooks with explicit learner approval. After restart normal approval succeeded. Slow Hugging Face transfers were stopped; the learner authorized pinned BAAI ModelScope commit e44369c5623cc146f016da906583db4ee0e3488d, whose ten runtime file hashes match the canonical Hugging Face artifact. Bounded range downloads validate response ranges and the full official weight SHA-256. No inference API is used.
    Validation: 702 offline tests pass, plus actual local embedding inference and packaged-install checks. CPU FP32, four compute/one interop thread, 168 warm timed requests per backend. English complete admission improves 4/10 -> 10/10, mixed 5/6 -> 6/6; original Chinese 9/9 and paraphrase 11/12 are retained. BGE warm p95 55.54 ms and peak RSS 2.01 GiB pass the frozen 500 ms/4 GiB gates. P02 clauses rank 9/6, so complete coverage still fails; exact top-1 remains 11/12 but EX10 regresses while EX09 improves. Keep BM25; strict matching, larger-pool/reranking or fusion require a separate reviewed need. No generated-answer evaluation, external model API call or Git commit. See [R2b results](../docs/rag-local-baseline.md#r2b-execution-results--complete).

- [x] **I2-R2c — Hybrid recall and fixed rank fusion.** Compare BM25/BGE candidate union and standard RRF before adding a model reranker.

    Scope and implementation order accepted; input freezing, pure fusion and retriever composition delivered. Fixed equal weights and rank constant 60; compare route windows 8/8 and 16/16 with both R2b single-route baselines. Final top-8, 4000-token evidence budget, CPU FP32 and 4 GiB/500 ms resource gates remain unchanged. Strict identifier matching, reranker, vector database and UI integration are separate slices.
    Input freeze delivered (2026-10-30): r2c_freeze.json pins the unchanged R2b inputs and 12 new annotated queries; protocol SHA-256 34b178cbdbe0bb2974914b9a50a3cfc4f5bea0eaf083e6c1d080373ce12e4727. Source labels resolve against local evidence without retrieval or model execution. The new set is same-corpus validation with related intents explicitly grouped, not blind generalization. Each configuration warms five declared queries per unique corpus and times all 68 queries for three rounds (204 preparations). All 705 offline tests pass, including three freeze checks; the source archive preserves the four new fixture/test files byte for byte and excludes local/private artifacts.
    Rank fusion delivered (2026-10-30): hybrid.py contains a pure equal-weight fuse_rankings function and immutable RankContribution/FusedHit records over existing Corpus/Hit types. Complete candidate union, one-based contributions, canonical evidence validation, per-route duplicate rejection, finite negative-score preservation and deterministic corpus-order ties are covered by 14 synthetic tests. All 719 offline tests and source-rebuilt installed tests pass. No real retrieval/model execution or frozen-input changes occurred.
    Retriever composition delivered (2026-10-30): frozen HybridKnowledge injects caller-owned retrievers over a checked identical corpus; prepare_detailed returns context and complete ranking without repeated query encoding or shared last-result state. Sequential fixed-window calls preserve the query, propagate errors, distinguish successful emptiness, preflight reference budgets and observe cancellation at stage boundaries. Running synchronous calls are not forcibly interrupted. 23 new checks include overlapping-request/cancellation isolation and actual BM25/Dense classes with a substitute encoder. All 742 offline and source-rebuilt installed tests pass; no frozen hybrid rankings or real model inference ran.
    Experiment delivered (2026-10-30): compare_hybrid.py and diagnose_hybrid.py run four isolated configurations and collect context/trace in one query pass. Each worker indexes each corpus once, warms five declared queries per corpus and times 204 preparations; 816 total timings have consistent repeated ranks/admission. The shared R2b monitor is reused and strengthened for child cleanup and effective-peak gate checks. All 758 offline/source-rebuilt installed tests pass. RRF 8/8 and 16/16 retain original Chinese 9/9, paraphrase 11/12, English 10/10 and mixed 6/6; new GDUT improves BM25 5/8 / dense 7/8 -> hybrid 8/8. Hybrid p95 is 51.75/54.02 ms, effective peak RSS 1.934/2.045 GiB, both within unchanged gates. RRF16 covers all 37 development GDUT candidate sets but P02 clauses fuse to ranks 9/17 and miss top-8. EX10 remains a case-sensitive tied-score regression; exact aggregate 11/12 hides it. Experiment complete, production promotion unapproved; overall I2 remains open and default stays BM25. No labels/parameters/budgets were tuned, no external model API or Git commit. See [R2c results](../docs/rag-local-baseline.md#r2c-execution-results--complete).

- [x] **I2-R2c-Metrics — Version retrieval evaluation and re-score saved observations.**

    Delivered on 2026-10-30: independent v1 relevance sidecar, explicit three-stage/empty/unjudged/macro contract, pinned isolated Ragas 0.4.3 ID precision/recall adapter, graded nDCG and saved-report integrity checks. All 68 queries remain unchanged (59 answerable); 1,653 source-reviewed relevance judgments are assistant-authored and pending learner review, post-hoc and unblinded. Four original reports are re-scored with network blocked; no retrieval/model/API execution. Dense nDCG@8 0.9051 exceeds RRF8/16 0.8804/0.8771 despite hybrid's higher mandatory complete coverage. RRF16's relevant recall falls from union 1.0000 to top-8 0.9308; no observed context-budget loss. BM25 precision has 51 numeric cases versus 59 for other configurations, with eight empty answerable results explicitly retained as zero recall. Validation: 777 offline tests, three actual Ragas integration tests and source-rebuilt installed tests pass. Historical reports/freezes/defaults preserved; overall I2 open, P13 paused, no Git commit. See [evaluation contract and results](../docs/rag-retrieval-evaluation.md).

- [x] **I2-R3 — Deliver the complete local MLX RAG baseline.**

    Scope accepted and implemented on 2026-10-30: preserve the GDUT corpus/33 structural units; select BGE-M3 MLX FP16 and Qwen3-Reranker-0.6B MLX 4-bit from pinned ModelScope revisions. Add embedded Chroma persistence, reuse BM25/RRF and context budgets, rerank the full candidate union, constrain/validate grounded JSON and connect the existing UI. Detailed model/backend/quantization tuning is deferred. Model lifetimes belong to the composition context; invalid output is not displayed/saved or automatically retried.
    Verification: all 795 offline tests pass, including real Chroma reuse/isolation/repair and structured-answer/session tests. Actual MLX checks cover vectors, padding and relevance logits with network blocked; all 68 frozen queries were run. For 59 answerable cases, required completeness improves 58/59 -> 59/59 and nDCG@8 0.8771 -> 0.9151; P02 clauses reach ranks 7/4 and EX10's correct candidate reaches rank 1. Preparation p95 2.819 s, peak RSS 2.50 GiB; the earlier proposed 2-second latency target is not claimed as passed. The v1 post-hoc source labels still await learner review; actual generated-answer quality is unmeasured. UI/browser and source-rebuilt package checks are recorded in [the pipeline guide](../docs/rag-baseline-pipeline.md). Overall I2 remains open; P13 remains paused. No external model API; .codex/config.toml preserved. Git delivery completed on 2026-11-02 in c0c1325, together with the Dashboard; original measurement dates/results remain unchanged.

- [x] **I2-R3-Conversation — Add Agent-directed lookup with versioned evidence.**

    Implemented and verified on 2026-11-10. The local knowledge UI exposes Auto, Require evidence and Search again. One read-only lookup tool searches or reuses a same-conversation batch after a revision check. Explicit local publication stages a validated source/index snapshot, then switches it atomically. Version conflicts discard buffered output and allow one fresh attempt within the remaining turn budgets. Verification covers 808 offline tests, scripted models with real Chroma and Chrome on both BM25 and local MLX paths. Cross-session memory is deferred to I3. The changes are pending Git delivery. See [the knowledge conversation guide](../docs/rag-baseline-pipeline.md#knowledge-conversations).

    Follow-up verified on 2026-11-11: knowledge provider requests JSON output, request-only instructions include the current answer schema and a complete example, and local validation logs distinguish invalid JSON, missing fields and invalid field values. Safe field/code details persist with failed turns. All 815 offline tests pass using scripted responses and mocked provider requests. Historical invalid_output records retain their original classification. A user-run live smoke check answered the teacher mobile VPN configuration question in Auto mode and saved two citations after one search. The saved run records two model calls and 4,980 provider-reported tokens. This check covers the live output path for one question. Broader answer quality and latency remain unverified.

- [ ] **I3 — Memory decisions.** Separate per-run working context from persistent memory and implement explicit write/read/eviction rules.

    Scheduling: Phase 2, after I2. Start with explicitly saved user preferences. Review experience learning from verified outcomes (RSI) as a separate slice.
    Dependencies: E1/E2, E1a/E2a and E3, plus information requirements clarified with I2 where relevant. Cross-session memory is required Layer 1 product scope; review concrete default read/write/update/expiry behavior separately from conversation, task state and external facts.
    Accepted scope: reusable memory contains user-scoped preferences and experience derived from work. Read old sessions only on explicit request. Session records can supply history or a record identifier for a new business lookup. The current business system determines business status; an unavailable lookup leaves it unverified.
    First-slice design accepted on 2026-11-23: explicit requests produce a visible proposal; one Save confirmation authorizes the displayed change. Server-derived ownership, per-run snapshots, current-turn overrides, revision-aware replacement/deletion, and offline acceptance are documented in [User Preference Memory](../docs/user-preference-memory.md).
    Acceptance when assigned: selective reuse, update/expiry, isolation, provenance, stale/conflicting information and cancellation are testable. The preference slice uses local SQLite; RSI storage and extraction remain to be reviewed.

    RSI screening (2026-11-23): six paired colloquial retrieval queries showed complete required evidence for both original and manually rewritten queries, with no coverage gain. The three saved workspace-tool conversations have six successful calls and no failure/recovery chain. Five existing controlled recovery tests passed. Concurrent-edit conflict followed by rereading and targeted replacement is the strongest controlled candidate, with final-file verification; its model decisions are scripted and the tool already supplies a reread instruction. Autonomous recovery and learning benefit remain unverified. No RSI source or held-out set is frozen. See [RSI case screening](../docs/rsi-case-screening.md).

    Authorized DeepSeek check (2026-11-23): the same temporary-file task completed in control and induced-conflict runs. Control used four model calls/three tools; conflict used six/five. The model reread after one rejected edit, updated its match text, preserved the concurrent owner change, and verified the final file. No repeated stale edit or avoidable extra branch was observed. This verifies autonomous recovery for one controlled example; RSI benefit remains unverified. No implementation or Git commit.

- [x] **I3-Preferences — Explicit, cross-session procedural format preferences.** Delivered on 2026-11-23. SQLite transactions preserve revision checks and confirmation receipts; run snapshots supply bounded presentation context. Chat proposals require Save confirmation, and the management UI supports replacement and deletion. Verification covers 835 offline tests including 13 preference-specific tests, browser controls, restart/recall, and the existing workspace and knowledge paths. Authorized live UI acceptance passed save confirmation, new-conversation reuse, current-turn override, subsequent reuse, and deletion with the default BGE pipeline and configured DeepSeek model. A follow-up exposed a skipped-lookup validation failure; revised mixed-request instructions, offline regression, and a live recheck passed. Seven live turns and their outcomes remain recorded in the separate acceptance data directory. See [live acceptance](../docs/user-preference-memory.md#authorized-live-ui-acceptance). RSI remains under I3 for a separate requirements/design cycle. No Git commit.

- [x] **I3-RSI-Mechanism — Fixed-source recovery experience lifecycle.** Delivered on 2026-11-23. The authorized successful edit-conflict recovery is packaged with a pinned hash. A bounded model adapter extracts a constrained recipe; source/contract/local replay checks precede activation. Scoped SQLite records support idempotent extraction, snapshots, stop, revalidation, dependency invalidation, and deletion tombstones. The UI exposes source review and lifecycle controls. Verification: 851 offline tests including 16 experience-specific tests; RSI, preference, workspace approval, restart, and local BGE knowledge browser checks pass. Source/wheel resource checks pass. Actual benefit remains unmeasured, including in the UI. No external model API or Git commit during implementation. See [RSI experience](../docs/rsi-experience.md).

- [x] **I3-RSI-Benefit — Evaluate experience usefulness independently.** Compared no experience with applicable experience under the frozen v1 protocol and reviewed all 36 live DeepSeek outcomes.

    Runner acceptance: all 36 scripted assignments and 854 offline tests passed, including supervisor timeout and paired scoring checks. Live result: B completed 9/9 conflict tasks and A completed 8/9. Call means were equal over eight jointly successful conflict pairs. The read-only control had one B answer contradicting a successful read despite equivalent treatment-free inputs; it counted as a paired regression under v1. The benefit gates were not met. Both task failures and per-run review reasons are retained. See [RSI benefit results](../docs/rsi-benefit-protocol.md#live-comparison-results).

    v2 is paused. Existing conflict feedback already prompted successful rereads and no stale edit repeats. The 14 experience-matched pairs with equal call counts used 18.0% more input tokens in B. Reopen only when repeated traces show a material decision error after a successful reread. Freeze fresh evaluation cases and a cost criterion, then compare feedback-only recovery with experience injected after confirmed conflict feedback. Preserve correctness and permission controls. See [the retrospective and restart conditions](../docs/rsi-benefit-protocol.md#retrospective-and-v2-pause).

- [x] **I4 — Run diagnosis drill.** Explain one trace end to end and identify a concrete cost, latency, or reliability issue with evidence.

    Dependencies: I1 and the requirements/design gates for new enterprise observations. Reuse existing usage/events and deterministic cases, then diagnose an agreed application behavior as it is implemented.
    Acceptance when assigned: distinguish usage from estimates, attempts from completed steps, and local correctness from effectiveness or capacity. New observations have a defined purpose and overhead boundary. Broader evaluation remains paused; service capacity stays under P12 and delegation stays under P11.

    Verification: the offline knowledge trace makes two model attempts and one tool call. The first response reports 120 tokens and the second omits usage. Run details report 120 tokens with coverage of one of two responses, so partial usage remains visible after reopening. Model and tool durations are stored separately. The saved live VPN turn recovers two model calls, one tool call and 4,980 reported tokens. Its historical stage timings are unavailable. All 816 offline tests and the knowledge browser regression passed.

## 13. Enterprise Core Requirements and Logical Design

The three-layer positioning and Layer 1 priority are confirmed. E1/E2 completion
records below remain reference-application evidence. E1a separately accepted core
requirements and seven cross-cutting supplements; E2a separately accepted logical architecture and U1/U2/U3 closure on 2026-10-29.
Neither requirements acceptance nor prior reference reviews imply implementation.

- [x] **E0 — Record the top-level draft.** Capture the enterprise internal service assistant direction without selecting a detailed first workflow.

    Dependency: the accepted top-level discussion and the learner's documentation-only request. Scope: [requirements and architecture draft](../docs/enterprise-service-assistant.md), plan, checklist, and navigation links.
    Validation: business goals, core concepts, logical module responsibilities, information flow, extension points, and Harness reuse/gaps are recorded in English. All users are employees with distinct responsibilities and authority. IT services and onboarding remain abstraction checks; no employee-only/HR-only MVP, business workflow, API contract, database, or technology is fixed. Recording this draft does not complete E1/E2 or authorize implementation.

- [x] **E1 — Review top-level requirements.** Establish the product boundary and observable outcomes before choosing a business implementation slice.

    Dependency: E0. Scope: employee needs, supported outcome categories, actor/subject/authority distinctions, sources of truth, continuity expectations, exception obligations, and qualitative quality goals.
    Confirmed scope: self-initiated and assigned internal service handling and collaboration, excluding general report writing/research. Decisions cover participant recommendation and selection, authorized acting on behalf, task-tree ownership, category-based acceptance including root tasks, correction, unavailable checks, and collaboration exceptions. Existing enterprise workflows supply the rules; delegation or reporting relationships do not expand access to progress, materials, personal information, or subtree details. Full decisions are maintained in [E1 Scope Decisions](../docs/enterprise-service-assistant.md#e1-scope-decisions).
    Review outcome: accepted by the learner on 2026-10-28 after the Chinese walkthrough. The six assistant capabilities and acceptance criteria establish the target requirements baseline. Enterprise institutions are external constraints, not policies to redesign or exhaustively enumerate. Recursion/cycle handling and multi-agent implementation are not selected. No business implementation is started.
    Review artifact: [E1 requirements baseline](../docs/e1-requirements-review.md). Each capability states user value, input, expected result, and accepted observable criteria; cross-capability review cases cover normal handling, clarification, collaboration, correction, uncertainty, and resumption. Acceptance is requirements evidence, not implemented capability or model-effectiveness evidence.
    Rule uncertainty: missing, conflicting, or unavailable rules pause affected operations, preserve progress, and require an explanation and adjudication by an authorized responsible person. Unaffected work with a clear governing basis may continue. The Agent must not invent rules or expand authority.
    Acceptance: goals and exclusions are coherent; completion, submission, approval, unknown outcomes, and handoff have distinct meanings; assumptions and open questions are explicit. Keep this review above detailed workflows, interfaces, databases, and implementation assignments.

- [x] **E1a — Review enterprise core delivery requirements.** Supplement the accepted reference-app needs with the confirmed complete Layer 1 product scope.

    Dependencies: E1 and the learner-confirmed three-layer positioning. Scope: [accepted core requirements](../docs/enterprise-harness.md#e1a-accepted-layer-1-requirements), including built-in RAG/context/memory/workflow, integrated defaults, enterprise inputs, capability boundaries and observable criteria.
    Review outcome: accepted on 2026-10-28 after the learner requested CR-1 through CR-7: staged delivery truth, safe continuation, concurrent/stale updates, data/access lifecycle, explicit degradation, aggregate task budgets and representative evidence. Existing completed history is preserved. Configuration/version changes and module lifecycle/replacement mechanisms remain E2a discussion items.
    Validation: requirements and seven supplements are documented; all four capabilities remain Layer 1; target delivery and actual runtime evidence remain distinct. This is learner requirements acceptance and documentation validation, not new code/test evidence or implementation authorization.

- [x] **E2 — Review logical architecture.** Validate responsibilities, information ownership, flow, and extension boundaries against E1.

    Review outcome: the learner accepted the logical design on 2026-10-28 after the Chinese walkthrough. Eight responsibility units, information ownership, model proposal/case coordination/execution/acceptance boundaries, and extension principles form the target design baseline. No framework, API/database design, business implementation, or Git commit is authorized.
    Review artifact: [E2 logical architecture baseline](../docs/e2-logical-architecture.md) includes an illustrative room/access task with checker unavailability and root review. The example tests the architecture but does not select the first delivery slice. Design acceptance does not establish implemented enterprise behavior.
    Dependency: E1. Acceptance: distinguish conversations, cases, per-run state, and external business records; show where knowledge, memory, planning, authorization, execution, and verification cooperate; demonstrate how contrasting services can share mechanisms while retaining their rules. Separate implemented Harness behavior from target application capabilities. No package, API, storage, framework, or deployment commitment is required.

- [x] **E2a — Review integrated core composition and necessary gaps.** Extend the reference architecture to core module collaboration, defaults and adapter boundaries.

    Review outcome: completed on 2026-10-29 after the learner accepted [U1/U2/U3 closure](../docs/enterprise-harness.md#e2a-closure-review-before-e3): minimal logical collaboration/result meanings, staged gap allocation and normal/failure responsibility walkthrough. CO/CX/UB/PC/LC/AS principles remain accepted. Frameworks, exact schemas, storage, parameters and implementation mechanisms are explicitly deferred to slice review.
    Validation: logical design and closure acceptance are documented, with static source evidence for reusable runtime mechanisms and gaps. This is not executable-test or model-effectiveness evidence. Existing [x] records stay unchanged; no code, framework selection or Git commit is assigned.
    Dependencies: accepted E1a and E2. Scope: [core composition proposal](../docs/enterprise-harness.md), run/conversation/task/memory/source ownership, safe update/recovery/degradation/budget mechanisms, default setup, resource lifecycle, compatibility and evidence-based runtime gaps.
    Acceptance: evidence, memory and business facts are not conflated; replaceable implementations preserve required core contracts; plugins reuse the core and enterprise adapters supply trusted inputs. Existing runtime code is changed only for a demonstrated reviewed gap, not through an automatic refactor or premature plugin engine.

- [ ] **E3 — Plan progressive enterprise core delivery.** Deferred to Phase 2 after the basic UI Agent; refine one complete need at a time rather than all subsystems up front.

    [E4 service routing slice](../docs/e3-service-routing.md) is implemented. One service per turn, explicit prioritization, scoped evidence, and pending clarification persistence passed offline acceptance. All 860 tests and the eight GDUT browser cases passed, with both lexical and BGE retrieval. Live-model routing effectiveness remains unmeasured.

    Scheduling: one narrow local Chinese requirement has resumed by explicit learner instruction. The learner required replacing the primary encyclopedia corpus with enterprise-relevant document profiles. Four official GDUT IT-service pages are selected, with initial source-grounded question specifications in the [active review](../docs/rag-local-baseline.md); CMRC and engineering cases are auxiliary. Prior broader proposals and framework surveys remain background; the explicitly assigned R1 local baseline is implemented and offline-verified.

    Progress: W1/W2 semantics accepted: short text, lists/simple tables, citable evidence first, trusted scope, bounded context, distinct result/error meanings and explicit resource ownership. The [delivery review](../docs/e3-grounded-assistance.md) also records the W3 official-documentation comparison of LlamaIndex, Haystack, RAGFlow and Dify; no candidate selected or integration check executed. For the active local slice, Chinese first and document-driven selection are accepted. The GDUT reference corpus, structural evidence units and BM25S/jieba baseline are accepted. R0 user-local material, package versions, numeric settings and R1 implementation are recorded in the active baseline. Redistribution permission remains unestablished; source originals stay local. Learner review and real-model effectiveness remain separate. W1-W8 dependencies and GA-01-GA-15 acceptance remain the delivery proposal; E3 stays unchecked.
    Design decisions: D1 accepted on 2026-10-28: application-triggered retrieval, preserving later model-directed extension. W1/W2 semantics and an embedded-retrieval default are accepted on 2026-10-29, retaining the independent knowledge-service adaptation boundary without assigning both implementations. LlamaIndex and Haystack comparison is paused; neither framework is selected. D2 covers solution selection and D3 application context integration; the earlier encyclopedia-driven BM25-first recommendation was withdrawn, and a new GDUT-based BM25S/jieba design was subsequently accepted. No custom RAG algorithm or general pipeline research is assigned. R1 now supplies a text manifest, reviewed GDUT units, fixed development budgets and transient-reference integration. This does not select future memory/workflow or enterprise-service implementations.
    Dependencies: E1, E2 and E1a/E2a supplements. Acceptance: a reviewed complete core increment has explicit default behavior, enterprise inputs, reusable-solution selection, integration/replacement boundaries, concrete dependencies/files/helpers and verification evidence. Learner-led requirements/design guide AI-led development/testing; each slice checks cross-module behavior. This planning item does not start development or resume P13.

## 14. Basic UI Agent — Current Phase 1

The learner selected local service + browser and delegated implementation on
2026-10-29. UI1-UI3 reuse the runtime without changing its loop. See
[UI baseline guide](../docs/ui-agent-baseline.md). UI4 keeps the experience-review gate.

- [x] **UI1 — Agree the first UI product boundary and client form.**

    Outcome: local-only Starlette/Uvicorn backend and plain HTML/CSS/JS browser client, one user and one active run. The learner delegated design and implementation; no extra UI design participation is required.
    Dependencies: existing runtime/F1 and the accepted two-phase route; E3/RAG is not a prerequisite.
    Scope: single-user baseline, web versus desktop and local versus hosted execution, representative tool task, necessary configuration, visible results and errors.
    Acceptance: the learner reviews minimum scope, exclusions, executable workspace ownership and observable cases; one initial client is chosen without requiring an enterprise platform.
    Verification: normal tasks, denied operations, cancellation and session separation exercise the existing mechanisms through the new adapter. The implementation was explicitly delegated; no real model call occurred.

- [x] **UI2 — Complete one visible question/tool/result path.**

    Validation: actual run_agent_async integration, per-run owned model resources, visible tools/results and completed-session persistence. Local offline browser checks exercise the real read tool, not a canned tool response.
    Dependencies: UI1 and the learner's implementation request.
    Delivered scope: necessary client/backend assembly, one supported model configuration, selected workspace, visible tool requests/results and final run outcome.
    Acceptance/verification: a bounded read-only task works through the actual UI/backend/runtime path with deterministic offline model coverage and a browser/client check; actual provider effectiveness requires separately authorized evidence.

- [x] **UI3 — Control execution from the UI.**

    Validation: UI-correlated one-shot approval/denial, stale-confirmation rejection, cancellation cleanup, bounded single-run admission, workspace-partitioned saved history and refresh inspection. New offline controller/HTTP checks include actual denied edits, failed persistence and provisional-stream failure without replay.
    Dependencies: UI2 and the delegated design/implementation request.
    Delivered scope: correlated approval/denial, stopping model/tool/approval waits, and new/switch/reopen completed conversations.
    Acceptance/verification: denied or stale confirmation cannot execute a tool; cancellation settles to an honest outcome; duplicate requests and session switches cannot mix runs or histories. Reuse runtime semantics; do not imply durable active-task recovery.

- [x] **UI4 — Accept the basic UI delivery.**

    Technical checkpoint (2026-10-29): 658 offline tests pass without skips, including 18 UI controller/HTTP checks. Local Chrome smoke checks cover approve/deny/cancel, refresh, conversations and 320/768/1280px layouts with no page errors. Message display now separates user/assistant content, groups tools with observations, renders safe Markdown/code with copy controls, preserves disclosure/scroll state and avoids duplicate completed output. Offline browser regressions cover these states and untrusted HTML/links. Distribution verification is recorded in the UI guide. No real model API was called. The checkbox remains open for learner experience review; technical delivery is implemented. The learner explicitly authorized starting the narrow local RAG requirements/design without waiting for this checkbox.
    Dependencies: UI2-UI3 and learner experience review.
    Scope: documented startup, configuration errors, supported-platform limits and representative end-to-end demonstration.
    Acceptance/verification: a new user can follow setup, complete the agreed task and inspect denial/cancellation/failure behavior; appropriate regression, packaging and client checks pass. Documentation separates offline evidence from any authorized live demonstration. Only then schedule the next concrete enterprise enhancement; do not automatically start all deferred work.

    Delegated acceptance: 816 offline tests passed. Local Chrome covered approval, denial, cancellation, refresh, history, Markdown and responsive layouts. A clean workspace without provider credentials received the documented configuration error. Offline source and wheel builds included the browser assets. The learner delegated acceptance and authorized starting the I2 review.

- [x] **First-start model setup.** Launch the local UI with one command, enter a DeepSeek key in the browser when needed, and send a first chat message. Existing environment, workspace or saved credentials skip setup. Startup and setup stay offline.

    Verification: all 907 offline tests passed. Chrome checked clean setup, saved configuration after restart, and an existing workspace `.env` using a scripted provider. See [first-start setup](../docs/ui-agent-baseline.md#connect-the-default-model). Browser-guided document import and RAG preparation are next. The E6 HTTP backend option is deferred.

- [x] **First browser document import.** Publish one local text document in the background with keyword search or available local hybrid resources. Preserve existing conversations, historical citations, and the prior revision when replacement fails.

    Verification: 910 offline tests passed. Chrome checked initial import, citations, replacement recovery and restart with a scripted provider. See [the browser import guide](../docs/ui-agent-baseline.md#import-a-local-document).

- [x] **Browser hybrid retrieval preparation.** Confirm the pinned ModelScope download, stage and verify models, and publish a new revision after local hybrid retrieval is ready. Keep the active backend available during preparation, cancellation and failure. See [hybrid setup](../docs/ui-agent-baseline.md#prepare-hybrid-retrieval-in-the-browser).

    Verification: all 913 offline tests passed. Local artifact fixtures exercised consent, integrity, disk checks, cache reuse and cancellation; Chrome exercised the confirmation and activation flow with an offline provider. Shipping the native runtime dependencies remains a separate task.

- [x] **macOS desktop app.** Open a native window, start and stop the local service with the app, and reuse saved model settings and workspace history through the existing UI backend. Add macOS menus, native dialogs and adaptive appearance. Keep the browser as a separate launch option.

    Verification: 913 offline tests passed. A native WebKit smoke check opened a new conversation through the app command, displayed a scripted response and quit with the service stopped. See [desktop distribution](../docs/cli-release.md#apple-silicon-desktop-installer-candidate) for release limits.

## 15. Planned Layer 1 Core Capabilities — Deferred Phase 2

Scheduling: after UI4, choose one concrete enhancement and complete its engineering
loop before expanding the queue. RAG, advanced context, memory, complex workflows
and capacity are not Phase 1 prerequisites.

These are Layer 1 responsibilities delivered through reviewed complete increments,
not a fixed module-building queue or optional business plugins. I2 (RAG/context),
I3 (memory), I4 (diagnosis), P11, P12 and P13 retain their single entries above.
Specific-purpose Layer 2 plugins follow useful core paths; Layer 3 enterprise
examples validate adaptation. Neither is a prerequisite for building a full
enterprise platform.

- [ ] **E4 — Need understanding, service routing, and handling plans.** Interpret goals and constraints, clarify gaps, identify supported services, and propose evidence-based approaches.

    Dependencies: E1/E2, E1a/E2a and E3. Acceptance to refine later: ambiguity and unsupported needs are handled explicitly, capabilities can be discovered and matched, plans respect constraints and expose confirmation/verification needs. Service/participant routing is a reference specialization using those core mechanisms. No intent taxonomy, candidate-ranking algorithm, or planner interface is fixed now.

    Follow-up: the E5 continuation and handoff and the E6 read-only and authorized submission slices are delivered.

- [x] **E4 service routing first slice.** Catalog validation, one-service routing, targeted clarification, source-scoped RAG, and saved session state are delivered. SR-01 through SR-08 and the existing knowledge browser regression passed offline.

- [x] **E4 handling plans first slice.** Routed plans include ordered steps, prerequisites, scoped citations, evidence gaps and confirmation points. The GDUT catalog requires S3 question 4 for deleted-token recovery, and the host enforces it before saving a plan. HP-01 through HP-07 passed offline and in Chrome. [Integration and acceptance](../docs/e3-handling-plans.md).

- [ ] **E5 — Continuing cases and workflow coordination.** Coordinate clarification, execution, external waits, handoff, and resumption while retaining observed results.

    Dependencies: E1/E2, E1a/E2a and E3; later prerequisites follow the chosen slice. This is Layer 1 continuing task/workflow scope. Acceptance to refine later: ownership and acceptance remain distinct from submission and subtree completion; the correct matter survives across conversations/runs, prior results remain traceable, and cancellation/resumption does not falsely imply completion or repeat completed actions. No state machine, persistence schema, or generic workflow engine is selected.

- [x] **E5 hosting case handoff first slice.** The sender confirms a single recipient by employee ID. A fresh authority check at recipient acceptance gates the atomic responsibility transfer. Revocation leaves the invitation pending and redacts inaccessible details. HO-01 through HO-03 passed offline and in Chrome across three independently authenticated identities. [Integration and acceptance](../docs/e5-hosting-case-handoff.md).

- [x] **E5 hosting result acceptance first slice.** Fresh authorized reads verify the implementation revision, report completion with a matching decision, or show recorded correction guidance. AC-01 through AC-05 passed offline and in Chrome. Normal and post-commit response-loss workflows also passed through return, correction, and completion of the same application. [Integration and verification](../docs/e5-hosting-result-acceptance.md).

- [x] **E5 parent and child acceptance first slice.** Parallel children retain independent results. Completion requires an authorized parent pass bound to both current child decisions. PC-01 through PC-04 passed offline and in Chrome, with the existing hosting workflow regressions. [Integration and verification](../docs/e5-hosting-parent-child-acceptance.md).

- [x] **E5 hosting case continuation first slice.** Explicit saves are scoped to the user and recheck record access. New conversations resume by application number, and a switch selects the target after an authorized E6 read. Timeout retries retain their own target. CR-01 through CR-05 passed offline and in Chrome. [Integration and acceptance](../docs/e5-hosting-case-continuation.md).

- [ ] **E6 — Service capabilities, business integration, and authority.** Connect service-specific rules and operations to shared execution and governance.

    Dependencies: E1/E2, E1a/E2a and E3; later prerequisites follow the chosen slice. Layer 1 owns capability/execution/governance contracts; Layer 2 specializes functions/business behavior and Layer 3 supplies actual enterprise configuration and mappings. Acceptance to refine later: actor and subject remain distinct, access/actions are enforced, confirmation and approval are separate, and outcomes can be reconciled. Do not predefine all adapters, API contracts, or storage.

- [x] **E6 authorized hosting submission first slice.** Preloaded drafts require a version-bound confirmation before submission. The simulator rechecks authority, persists the accepted application and receipt together, and fences attempts that closed without acceptance. WS-01 through WS-06 passed offline and in Chrome. [Integration and acceptance](../docs/e6-hosting-submission.md).

- [x] **E6 read-only hosting status first slice.** Exact lookup uses a server-owned demo identity and checks current access on every read. The Web conversation retains the locator within the same matter, and each result reflects the latest lookup. BQ-01 through BQ-06 passed offline and in Chrome. [Integration and acceptance](../docs/e6-hosting-status-lookup.md).

- [x] **VPN read-only migration.** VPN and hosting share record lookup and case continuation. Saved locators carry the service and record number, and a cross-service retry retains its intended target. Offline tests and Chrome verified fresh status, authorization and service isolation. [Reproduction and results](../docs/e6-vpn-read-migration.md).

- [x] **Combined hosting workflow acceptance.** One confirmed simulated submission supplies the application number for query, saved continuation, authorized handoff, and the recipient's continuation. Chrome covered normal submission and a lost response after commit. SQLite confirmed one dispatch, one application, one receipt, and one transfer per run. [Reproduction and results](../docs/e6-hosting-submission.md#combined-hosting-workflow).

## 16. Development Showcase

- [x] **D1 — Deliver the versioned presentation dashboard.**

    Delivered on 2026-11-02 in implementation commit c0c1325. The dashboard shows current modules, architecture, parameters, preset business/data/control flows and recorded evaluation evidence. Its synchronized snapshot targets that implementation commit: all ten delivered modules, including RAG and dashboard, are implemented; five future capabilities remain planned. Retired components are excluded. A standalone read-only entry point serves packaged/explicit snapshots without model, tool, database or evaluation execution. The explicit exporter resolves a commit without modifying Git or automatically promoting effectiveness evidence. Verification: 801 offline tests plus real Chrome navigation, simulation/keyboard controls, responsive layout and local-GET-only checks. RAG results retain their original measurement date; all five recorded runtime hashes match the selected commit. See [the guide](../docs/development-dashboard.md). .codex/config.toml and personal notes remain outside commits.

    Snapshot refresh on 2026-11-23: the packaged showcase now presents implementation commit `41d43fd`, with fifteen implemented modules, two planned modules, and separate records for the 905-test preflight and the local retrieval experiments. Chrome verified the added hosting and concurrent-read walkthroughs.

## Maintenance

Keep each task in its implementation stage and change its checkbox on acceptance; do not duplicate it in a separate completed list, evidence table, or backlog. Attach dependencies and validation to the same item. Counts above describe their historical checkpoints, not separate claims about the current tree.

Before implementation, review learner-led requirements and design, then provide the AI Agent's concrete assignment in chat: exact files, helper signatures, event/counter semantics, and acceptance cases. The AI Agent owns implementation/testing; the learner owns design decisions and acceptance. Future scopes above are planning hints, not settled interfaces. Use [plan.md](plan.md) for collaboration rules, [schemas.md](../docs/schemas.md) for contracts, and the [archive](archive/todo-through-2026-10-16.md) for detailed history. Preserve .codex/config.toml outside commits unless the learner requests otherwise.
