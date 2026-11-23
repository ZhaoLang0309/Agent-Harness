# Agent Harness Product and Learning Plan

## Objective

Build a usable, general-purpose open-source Python agent and learn to explain, implement, test, debug, and operate its components independently. The project should demonstrate agent engineering skills as a portfolio and resume project.

The product target is an enterprise general-purpose Harness with integrated core capabilities and usable defaults, plus optional functional/business plugins and enterprise adaptation boundaries. Progress follows requirements analysis -> design -> development -> testing and diagnosis. A working repository and independent learner understanding are separate outcomes to verify.

The learner is a graduate student with Python and machine-learning experience. Conversations use Chinese; code, comments, and repository documentation use English.

At the learner's request, [roadmap.zh-CN.md](../docs/roadmap.zh-CN.md) is the Chinese global planning companion. All other code/comments/documentation retain the English convention; todo.md remains the single task-status source.

## Accepted Two-Phase Delivery Route

Accepted on 2026-10-29: first deliver a usable general-purpose Agent with a UI
over the existing runtime; then progressively enhance it toward the enterprise
core target below. Broad RAG, advanced context, memory and workflow subsystem
work remains deferred. After the UI commit, the learner explicitly resumed one
local Chinese grounded-answer requirement; [its document-driven data profile and minimal
design](../docs/rag-local-baseline.md) is the active review, with no code assigned. Earlier E1/E2/E1a/E2a reviews
remain completed design background, not prerequisites to finish every subsystem.

| Phase | Deliverable | Gate |
| --- | --- | --- |
| 1. Basic UI Agent | One chosen client form with conversation, visible tool execution, UI approval, cancellation, basic sessions and necessary model/workspace setup | A new user can complete a bounded tool task through the UI, inspect the outcome and handle denial/cancellation/failure |
| 2. Progressive enterprise enhancements | One useful behavior at a time, such as sourced answers, improved context, selective memory or task continuation | Each need completes requirements -> necessary design -> implementation -> tests and experience review before expansion |

The learner selected a local Python service plus browser UI and delegated this
engineering slice to the AI Agent on 2026-10-29. UI1-UI3 are implemented and locally
verified; UI4 retains the learner experience review. The [UI guide](../docs/ui-agent-baseline.md)
records Starlette/Uvicorn transport and plain browser assets, owned resources,
single active execution and completed-session persistence. No desktop client,
hosted multi-user platform or new agent loop is introduced.

## Product Scope

The [enterprise Harness product/core baseline](../docs/enterprise-harness.md) owns
accepted E1a requirements/E2a logical architecture and the E3 delivery proposals.

| Layer | Scope | Priority |
| --- | --- | --- |
| 1. Enterprise general-purpose Harness core | Runtime, strong RAG, context management, cross-session memory, planning, continuing workflows, tools, governance and observation, integrated with defaults | Highest |
| 2. Optional functional/business plugins | Specific functions, business workflows and reusable connectors consuming the core | After useful core paths |
| 3. Enterprise adaptation/customization | Actual data, credentials, identity/authority, organizational mappings, systems and procedures | Reference adapters and examples; not a complete enterprise platform |

The project covers Layers 1 and 2, prioritizing Layer 1. Internal modularity and
backend replacement do not turn RAG, memory or workflow into optional Layer 2
plugins. Enterprises supply private environment information rather than assemble
the core capability stack. Each delivered core path needs usable defaults,
documented inputs, evidence and replacement boundaries.

The implemented repository currently supplies runtime/CLI mechanisms described in
[architecture.md](../docs/architecture.md), not the complete target core.
[The internal service assistant](../docs/enterprise-service-assistant.md) is a
reference application. Its accepted [E1 requirements](../docs/e1-requirements-review.md)
and [E2 logical design](../docs/e2-logical-architecture.md) remain completed
reference baselines. E1a core requirements and seven cross-cutting supplements
were accepted on 2026-10-28. E2a composition and U1/U2/U3 logical closure were
accepted on 2026-10-29. Detailed implementation mechanisms are deferred to slices.

E2a CO-1 through CO-6 are now accepted: centralized logical task-progress
ownership, applicable updates, duplicate/stale/effect handling, separate facts/
plans/conclusions, concurrent nonconflicting work, and external reconciliation.
CX-1 through CX-4 are also accepted: source provenance/limits, trusted scope and
conditions, context selection/composition after admission, and runtime final
guards. UB-1 through UB-4 are accepted: block affected use when permission is
unverified, handle validity by purpose, preserve faithfulness before compression/
decomposition, and charge extra work to continuing budgets with honest fallback.
PC-1 through PC-3 are accepted: adapt only for need with faithful reduction first,
check step/integration feasibility and reserve the finish before splitting, and
require progress or explicit stop. LC-1 through LC-4 are accepted: stable run
configuration with current conditions, validated resumption, explicit resource
ownership and controlled replacement. AS-1 through AS-3 are also accepted:
composition owns assembly/lifecycle, coordination owns progress, runtime owns
bounded execution. The [E2a closure review](../docs/enterprise-harness.md#e2a-closure-review-before-e3)
records accepted U1 logical contracts, U2 staged gap allocation and U3 requirement/
failure walkthrough. E2a is complete. Numeric budgets and implementation mechanisms
remain unselected and no full pipeline framework is selected by that logical-design review.

Enterprise institutions remain external sources of rules and authority. Preserve
the reference requirements for evidence, task hierarchy, acceptance, progress,
handoff and information visibility without hardcoding enterprise policies.
Prefer mature RAG and other commodity implementations; custom work focuses on
coherent core integration and necessary enterprise boundaries. No framework or
storage technology is selected. Do not rewrite working runtime mechanisms without
a concrete gap in the reviewed core contract.

## Collaboration

The working agreement changed on 2026-10-27: the learner leads requirements analysis and design; the AI Agent owns development, tests, fixes, and documentation for an agreed implementation task. This supersedes the earlier default of learner-written core code and manually transcribed engineering references. Earlier completion records retain their historical ownership.

Apply requirements analysis -> design -> development -> testing to each module as it evolves. Modules are design responsibility units; complete observable behaviors are delivery and acceptance units. Cross-module integration must be verified rather than postponed until all modules are individually implemented. Detailed files/helpers belong to an implementation slice after its requirements and design are reviewed.

1. Assign one complete, observable behavior at a time. Explain its mechanism and tradeoffs.
2. State the involved files, helper functions, interfaces, and acceptance criteria before implementation. Present concrete engineering tasks directly in the chat.
3. The learner owns problem definition, scope, business meaning, module boundaries, key strategies, design tradeoffs, and acceptance criteria. The AI Agent supplies questions, alternatives, counterexamples, and design review; drafting assistance does not replace the learner's decisions.
4. Once the design is confirmed and implementation is requested, the AI Agent writes the product code and tests directly, runs appropriate checks, fixes issues, and maintains English documentation. Manual core coding or transcription is optional when the learner explicitly wants that exercise. Reference files, when requested, remain complete files in chat; do not create temporary reference files.
5. Routine implementation details can be resolved within the agreed design. If implementation evidence requires changing confirmed requirements or logical boundaries, return that decision to requirements/design review. This working agreement does not itself start enterprise development; E1/E2 reference reviews remain accepted; E1a requirements and E2a logical architecture are accepted; E3 slice planning remains open. The learner separately authorized F1 foundation consolidation and the Chinese planning companion before E1. Earlier direct foundation and I1 implementation authorizations are historical precedents, not a substitute for a reviewed enterprise task.
6. Do not call real model APIs automatically. Live provider checks are learner-run unless separately authorized.
7. Do not create Git commits without an explicit request. Preserve the project-local .codex/config.toml unless the learner requests a change.
8. Completion requires verified behavior and understanding. Do not infer reliability, performance, or general task success from a smoke check.
9. Evaluation remains paused until the learner explicitly requests resumption. Focused offline correctness tests continue.

## Engineering Principles

- Keep orchestration explicit: messages, model requests, tool dispatch, and termination reasons have distinct owners.
- Use deterministic fake models to test orchestration independently of providers.
- Keep transport behind ChatModel. The current interface uses OpenAI SDK message/response types and project-owned tool-result payloads.
- Supply prompts, registries, limits, and cancellation from the caller; keep tool discovery in CLI assembly.
- Preserve correlated tool feedback, valid completed history, unknown usage, and compatible session storage.
- Keep model retries outside tool side effects; make budgets and cancellation ownership explicit.
- Maintain clear boundaries between orchestration, dispatch, request attempts, history, run state, and CLI resources.
- Treat the unrestricted local Bash runner as a development capability; permission policy and stronger isolation are separate engineering work.
- Separate conversation context, continuing service cases, per-run bookkeeping, and authoritative external business records.
- Separate knowledge guidance, selected reusable memory, and current business facts; preserve provenance and authority when composing context.
- Keep authorization, action confirmation, business approval, and outcome verification explicit and distinct.
- Preserve executed observations while revising plans; do not assume a timeout means an external action failed.

Current code ownership is documented in [Runtime Architecture](../docs/architecture.md). Observable behavior is documented in [Agent Contracts](../docs/schemas.md). Current progress and task IDs belong in [todo.md](todo.md).

## Milestone Roadmap

These are capability milestones, not calendar commitments. Detailed statuses and dependencies live in todo.md.

| Order | Milestone | Task IDs | Exit evidence |
| --- | --- | --- | --- |
| 1 | Run observability | P1-P2 | Per-run usage coverage and correlated JSONL traces |
| 2 | Model failure recovery | P3-P4 | Classified failures, bounded retries, cancellable backoff, and no repeated tools |
| 3 | Controlled tool execution | P5a-P6 | Policy decisions before side effects, CLI confirmation, and bounded output capture |
| 4 | Context management | P7a-P7b | Explicit size accounting and safe compaction preserving tool exchanges |
| 5 | First usable CLI release | P8 | Fresh installation, CI, documentation, and two reproducible workflows |
| 6 | Async and streaming | P9a-P9b | Owned task cleanup, cancellable requests, and complete streamed tool calls |
| 7 | MCP and reusable instructions | P10a-P10c | A real tool round trip, explicit connection ownership, instruction precedence, and async CLI integration |
| 8 | Recovery practice checkpoint | I1 | Bounded repairs, execution-origin decisions, replay guards, and offline drills |
| Preparation | Foundation consolidation and global outline | F1 | Shared runtime transitions, isolated registrations, clear CLI/application boundaries, regression and installation evidence, and a Chinese planning companion |
| 9 | Enterprise core requirements and logical design | E0-E3, including E1a/E2a | Preserve accepted reference baselines; review core delivery and composition, then plan a complete core slice |
| Phase 1 delivered; experience review open | Basic UI Agent | UI1-UI4 | Reviewed client/scope, complete tool task, approval/cancellation, sessions and documented setup; no enterprise subsystem prerequisite |
| Current narrow design; broader work deferred | Layer 1 core capabilities | I2-I4, E4-E6 | Integrated default RAG/context, memory, continuing coordination, tools and diagnosable outcomes; logical responsibilities guide slices, not isolated module building |
| Local read slice delivered; deployment follow-up deferred | Service operation and capacity | P12 | Local two-slot admission, principal isolation and recovery verified; deployment capacity awaits a representative backend, workload and service targets |
| Conditional | Bounded delegation | P11 | A demonstrated need plus isolated child history, aggregate budgets, and propagated cancellation |
| Separate track | Reproducible evaluation | P13 | Resume only on learner request; versioned cases, graders, and measured baselines |

The runtime foundations, I1 and F1 are accepted code checkpoints; E1/E2 are
accepted reference-application reviews. E1a core requirements and E2a logical
architecture are accepted. E3 now reviews one explicitly resumed local Chinese
RAG slice; broader context/memory/workflow design remains deferred.
UI1-UI3 now have implementation evidence; UI4 awaits the learner's experience review. No business code,
framework selection, hosted-capacity claim or evaluation resumption is implied.

## UI Baseline and Active Narrow E3 Review

The [UI baseline guide](../docs/ui-agent-baseline.md) records the selected local
service/browser form, implemented scope, observable cases and current limits. It reuses the existing runtime,
streaming/events, tool policies, cancellation and completed-session mechanisms.
UI integration gaps must be verified rather than assuming CLI interactions work
unchanged in a browser or desktop shell.

Deliver one complete behavior at a time: first a visible question/tool/result
path, then interactive control and session continuity. Each slice receives only
the design needed for its own acceptance; do not implement all API, storage and
UI layers separately before integration. Exact files/helpers/test commands follow
client selection and the assigned slice, not this planning update.

The [E3 RAG/context review](../docs/e3-grounded-assistance.md) and
[environment comparison](../docs/e3-delivery-strategy.md) remain broader Phase 2
background. The active scope is [local Chinese RAG](../docs/rag-local-baseline.md):
the learner selected four official GDUT pages covering hosting-policy clauses,
VPN procedures and FAQs. Table-specific validation remains deferred;
CMRC sample IDs and engineering cases are auxiliary. Paragraph-level splitting
is not selected. The learner accepted structural evidence units and BM25S/jieba
search-mode retrieval for R1. At the learner's subsequent explicit request, R1
was implemented with recorded settings, per-run evidence and browser source cards. Preserve accepted D1 application-triggered retrieval, W1/W2 semantics
and embedded retrieval as the future default with a knowledge-service adapter
boundary. No full pipeline framework, embedding model or vector database is selected. Framework comparison is paused, not the next activity. The accepted
progression is R0 material/cases -> R1 diagnosable end-to-end baseline -> R2
retrieval improvement -> R3 answer reliability -> R4 scale/operation. Diagnostics
and grounding controls start in R1. R1 design is accepted: original questions, per-run reference data, stable system
instructions and browser citations/source views. R0 local material and R1 offline
verification are complete; learner review and real-model effectiveness are distinct
remaining checks. No real model calls or Git commits were made.

On 2026-10-30, R1 audit fixed the external-cancellation retrieval status and R2a
added a focused 25-query diagnosis. Complete evidence admission is 20/21 on its
answerable development cases; the missing clauses rank 13/25. R2b should review
a controlled dense-retrieval comparison under unchanged units and budgets rather
than add a full stack. The learner subsequently accepted BGE-M3 dense as the
first experimental candidate on M4/16 GB, with peak memory <=4 GiB and warm
batch-1 embedding/retrieval p95 <=500 ms. Chinese, English-to-Chinese,
mixed-language and exact-string groups are separate gates; BM25 is retained.
R2b is complete: 31 additional frozen queries and the unchanged originals were
measured with both backends. The context-mode rewrite blocker was fixed at the
user-config layer. With learner approval, byte-identical weights were downloaded
from pinned BAAI ModelScope commit e44369c5623cc146f016da906583db4ee0e3488d and
all ten hashes verified against the original model artifact. On CPU FP32 BGE
passes peak RSS 2.01 GiB / warm p95 55.54 ms; English complete admission improves
4/10 -> 10/10, mixed 5/6 -> 6/6. P02 remains incomplete and EX10 case sensitivity
regresses even though aggregate exact top-1 stays 11/12. Overall I2 remains open;
no production default changed. R2c scope is now accepted: compare existing single
routes with fixed equal-weight RRF (rank constant 60), route windows 8/8 and
16/16, unchanged final top-8 and context budget. Reuse the existing model and
resource limits. The accepted order is input/recipe freezing, fusion, retriever
composition, then isolated stage-level comparison. Input freezing is delivered:
the unchanged 56 development queries plus 12 new annotated same-corpus queries,
separate split roles and explicit intent relationships, with 204 timed preparations
per configuration. No hybrid ranking or model execution occurred during freezing.
Standard fusion and its immutable contribution records are now delivered with
14 synthetic checks. Retriever composition is now delivered with 23 additional
checks, including same-corpus consistency, one-pass context/diagnostics,
cancellation/error propagation and request isolation. All 742 offline tests pass.
The isolated comparison is now complete with unchanged frozen inputs and 758
passing offline tests. Each configuration supplies 204 timings and single-pass
route/union/fused/context diagnosis. Both hybrids improve new GDUT coverage to
8/8 (BM25 5/8, dense 7/8) and pass resource gates (RRF8/16 p95 51.75/54.02 ms,
peak RSS 1.934/2.045 GiB). RRF16 has complete development candidate-union coverage,
but P02 clauses rank 9/17 after fusion; EX10 remains a tied-score identifier
regression. R2c delivery is complete without product promotion. At that checkpoint,
the next proposal was a bounded ranking-quality review. All R2c
results are now observed diagnostics for subsequent design, not untouched holdout.
Model reranking, strict-match routing and UI integration remain outside this slice.

The learner subsequently selected a complete baseline delivery rather than more
component-level optimization: BGE-M3 MLX FP16, Qwen3-Reranker-0.6B MLX 4-bit,
ModelScope downloads, embedded Chroma, existing BM25/RRF/packing, constrained
structured answers and UI integration. Keep the corpus and scenario unchanged.
See [the pipeline guide](../docs/rag-baseline-pipeline.md). Detailed tuning is
deferred until this usable path identifies a concrete need; no separate
backend-equivalence or quantization study is an implementation prerequisite.

The focused metric follow-up is complete: a separate relevance sidecar and
versioned contract re-score saved R2c observations through real non-LLM Ragas ID
metrics and graded nDCG. Required coverage remains distinct from general relevance;
empty/unjudged inputs and macro denominators are explicit. Source judgments are
assistant-authored, pending learner review and post-hoc/unblinded. Dense's nDCG
exceeds both hybrids; RRF16 has full relevant union recall but loses relevance in
top-8 selection. No retrieval rerun, external model API or product promotion.
See [the metric contract](../docs/rag-retrieval-evaluation.md); P13 stays paused.

Phase 2 starts from a concrete user-visible need, not a complete subsystem design.
For each component decision, explain the problem, alternatives, expected benefit,
verification and limitations. Diagnose the failing stage before adding complexity.
Do not require an optimal RAG pipeline, generic memory system or workflow engine
before delivering a baseline. P13 remains paused. The assigned R2b experiment
allows weight downloads and local embeddings only; external model APIs and Git
commits remain unauthorized.

## Workplace Practice Method

Use enterprise needs to connect the competencies named in the target role:
requirements and architecture, RAG/context selection, justified memory, intent
understanding, planning, business integration, workflow continuity, verification,
observation, and eventual service capacity. This is a training direction, not a
claim about measured interview frequency or production readiness.

For every module and later behavior slice, use this responsibility model:

| Stage | Learner responsibility | AI Agent responsibility | Reviewable evidence |
| --- | --- | --- | --- |
| Requirements analysis | Define the need, scope, authority, constraints, outcomes, and acceptance criteria. | Elicit gaps, organize requirements, and challenge assumptions and contradictions. | A requirements statement with normal, incomplete-information, and failure expectations at the agreed level of detail. |
| Design | Decide concepts, responsibilities, information ownership, strategies, tradeoffs, and failure boundaries. | Compare alternatives, review dependencies and testability, and identify hidden failure cases. | A design rationale explaining boundaries, alternatives, and how outcomes will be verified. |
| Development | Review whether the implementation preserves the design and understand its important decisions. | Implement the agreed task, reuse appropriate components, and resolve routine engineering details. | A concrete diff and an explanation of how the design maps to behavior. |
| Testing and acceptance | Judge the evidence against the original requirements and review remaining limitations. | Write/run correctness and integration tests, diagnose failures, fix code, and report evidence and limits. | Test results and acceptance evidence traceable to requirements; effectiveness/capacity claims require separate measurements. |

The learner confirms the design before a development task starts. A request to
implement an already confirmed design is sufficient authorization for normal
development and offline checks; do not add redundant permission steps. A failed
check may require a code fix or a return to requirements/design, depending on
which decision is wrong.

For an implementation assignment, state the complete behavior, dependencies,
files/helpers, and acceptance cases in chat. Finish each slice with a review of
the learner's explanation of the requirements, design choices, evidence, and
tradeoffs. Judge progress by that reasoning and the verified behavior, rather
than by how much code the learner typed.

Keep implementation evidence, design decisions, correctness checks, and measured
effects distinguishable. Component count or successful transcription is not a
competency gate. Use existing Harness mechanisms rather than rebuilding them
without a concrete need. Logical modules do not preselect separate services,
classes, a workflow engine, or a storage technology.

Requirements may identify effectiveness and capacity criteria early. The P13
evaluation implementation remains paused until explicitly resumed; live model
checks also require separate authorization. Focused offline correctness tests
continue when behavior is implemented.

The developer dashboard is a presentation surface, not an operations platform.
Use the selected Git commit for delivered implementation; uncommitted work is
in development, and unimplemented capabilities are planned. Remove retired
components from the current showcase. Keep code, configuration, documentation
and presentation content aligned as part of development/verification, then commit
scoped completed work promptly when authorized. Explicit no-commit requests
retain pending delivery status. Simulations use preset data and never execute
models, tools or evaluations. See [the dashboard guide](../docs/development-dashboard.md).

## Learning Risks

| Risk | Working response |
| --- | --- |
| Delegating implementation without owning the design | Ask the learner to explain requirements, alternatives, predicted behavior, and acceptance evidence |
| Individually complete modules failing to form a useful system | Deliver observable cross-module behavior and verify integration throughout |
| Frameworks hiding agent mechanisms | Keep the core loop and ownership boundaries visible |
| Infrastructure growing before useful behavior | Complete one user-visible path before expanding scope |
| Declaring an application capability complete because its runtime primitive exists | Verify the business requirement and outcome separately |
| Overgeneralizing from one service | Validate shared concepts against contrasting needs before promoting an abstraction |
| Unbounded execution or tool access | Introduce explicit execution budgets, policy, and isolation |
| Demonstrations overstating reliability | Keep smoke checks distinct from repeatable measurements |

## Open Planning Questions

- Weekly time available and target interview timeline remain uncertain; use evidence-based gates rather than dates.
- Budget for learner-run DeepSeek API checks.
- E1/E2 reference baselines and E1a/E2a core requirements/logical architecture are accepted; remaining mechanism choices belong to delivery slices.
- UI4 awaits the learner's local UI experience review; any changes should address a concrete observed need.
- The active local RAG review must settle only its necessary component/settings decisions; no full framework comparison or broader subsystem design is required.

These questions guide the requirements/design queue; no enterprise implementation is started by this plan update. Earlier decisions and dated evidence remain available in the [archived plan](archive/plan-through-2026-10-16.md).
