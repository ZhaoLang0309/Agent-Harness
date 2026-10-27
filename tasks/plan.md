# Agent Harness Product and Learning Plan

## Objective

Build a usable, general-purpose open-source Python agent and learn to explain, implement, test, debug, and operate its components independently. The project should demonstrate agent engineering skills as a portfolio and resume project.

The next learning stage applies that foundation to an enterprise internal service assistant. Progress follows requirements analysis -> design -> development -> testing and diagnosis. A working repository and independent learner understanding are separate outcomes to verify.

The learner is a graduate student with Python and machine-learning experience. Conversations use Chinese; code, comments, and repository documentation use English.

At the learner's request, [roadmap.zh-CN.md](../docs/roadmap.zh-CN.md) is the Chinese global planning companion. All other code/comments/documentation retain the English convention; todo.md remains the single task-status source.

## Product Scope

The existing product is a reusable runtime with configurable prompts, caller-supplied tool registries, model adapters, and a practical CLI. Repository inspection and editing remain accepted demonstrations. Keep this foundation maintainable and reusable while developing the application through composition.

The target application helps employees express internal service needs, obtain grounded guidance, and advance authorized work with verifiable outcomes. All users are employees; requester, subject, handler, owner, and approver responsibilities retain distinct authority. IT services and onboarding are examples for validating the abstraction, not fixed first-version workflows. The product is not restricted to an employee-only or HR-only entry point.

The [enterprise requirements and architecture draft](../docs/enterprise-service-assistant.md) owns business goals, core concepts, logical responsibilities, information flow, extension approach, and the relationship to the Harness. It describes planned capabilities, not implemented behavior. Concrete workflows, interfaces, databases, technologies, and deployment choices remain open.

Use the existing runtime as the foundation. Add abstractions, infrastructure, or dependencies only when a reviewed application need justifies them. Prefer mature components for commodity capabilities. The learner focuses on requirements, architecture, Agent strategy, integration tradeoffs, and acceptance decisions; the AI Agent implements and tests the agreed design.

## Collaboration

The working agreement changed on 2026-10-27: the learner leads requirements analysis and design; the AI Agent owns development, tests, fixes, and documentation for an agreed implementation task. This supersedes the earlier default of learner-written core code and manually transcribed engineering references. Earlier completion records retain their historical ownership.

Apply requirements analysis -> design -> development -> testing to each module as it evolves. Modules are design responsibility units; complete observable behaviors are delivery and acceptance units. Cross-module integration must be verified rather than postponed until all modules are individually implemented. Detailed files/helpers belong to an implementation slice after its requirements and design are reviewed.

1. Assign one complete, observable behavior at a time. Explain its mechanism and tradeoffs.
2. State the involved files, helper functions, interfaces, and acceptance criteria before implementation. Present concrete engineering tasks directly in the chat.
3. The learner owns problem definition, scope, business meaning, module boundaries, key strategies, design tradeoffs, and acceptance criteria. The AI Agent supplies questions, alternatives, counterexamples, and design review; drafting assistance does not replace the learner's decisions.
4. Once the design is confirmed and implementation is requested, the AI Agent writes the product code and tests directly, runs appropriate checks, fixes issues, and maintains English documentation. Manual core coding or transcription is optional when the learner explicitly wants that exercise. Reference files, when requested, remain complete files in chat; do not create temporary reference files.
5. Routine implementation details can be resolved within the agreed design. If implementation evidence requires changing confirmed requirements or logical boundaries, return that decision to requirements/design review. This working agreement does not itself start enterprise development; E1-E3 remain pending. The learner separately authorized F1 foundation consolidation and the Chinese planning companion before E1. Earlier direct foundation and I1 implementation authorizations are historical precedents, not a substitute for a reviewed enterprise task.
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
| 9 | Enterprise requirements and logical design | E0-E3 | Recorded draft, reviewed requirements, reviewed boundaries, and a justified first training slice |
| Later | Application capabilities | I2-I4, E4-E6 | Grounded information, justified memory, service understanding, continuing cases, authorized integrations, and diagnosable outcomes |
| Later | Service operation and capacity | P12 | Reviewed workload, isolation and ownership requirements, bounded admission, cancellation/degradation behavior, and measured capacity |
| Conditional | Bounded delegation | P11 | A demonstrated need plus isolated child history, aggregate budgets, and propagated cancellation |
| Separate track | Reproducible evaluation | P13 | Resume only on learner request; versioned cases, graders, and measured baselines |

The runtime foundations, I1, and F1 are accepted checkpoints. Next comes E1 requirements review, followed by E2 logical design review and E3 training-slice planning. Application implementation waits for those gates. The ordering and acceptance cases of later capabilities will follow the reviewed needs; they are not a fixed module-building sequence. A hosted service starts only when a concrete workload is defined, and delegation requires evidence that it adds value. Progress on these tracks does not automatically resume evaluation.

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
- Top-level business scope, authoritative information ownership, and quality expectations to resolve in E1.
- Logical boundary and extension questions to resolve in E2 before choosing a first implementation slice in E3.

These questions guide the requirements/design queue; no enterprise implementation is started by this plan update. Earlier decisions and dated evidence remain available in the [archived plan](archive/plan-through-2026-10-16.md).
