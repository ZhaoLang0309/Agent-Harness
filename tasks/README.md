# Task Documents

Start with [todo.md](todo.md) for the current checkpoint and next requirements/design task. Use [plan.md](plan.md) for direction and working agreements. The product is a three-layer enterprise general-purpose Harness: integrated core first, functional/business plugins second, enterprise adaptation third. E1/E2 reference reviews and E1a/E2a core requirements/logical architecture are complete; UI1-UI3 now deliver a local service/browser baseline; UI4 retains the learner experience review. The learner has now explicitly resumed one local Chinese RAG requirements/design slice after the UI commit. The accepted route delivers one enhancement at a time. Broad E3 framework surveys and larger subsystem work remain deferred.

## Ownership

| Document | Contains | Update when |
| --- | --- | --- |
| [plan.md](plan.md) | Stable goals, collaboration rules, architectural principles, and milestone ordering | Direction or working agreements change |
| [todo.md](todo.md) | One staged checklist covering completed [x] and outstanding [ ] tasks, with dependencies and validation attached | A slice starts, is reviewed, or is accepted |
| [Enterprise Harness core](../docs/enterprise-harness.md) | Accepted E1a requirements/CR-1-CR-7 and E2a CO/CX/UB/PC/LC/AS principles plus U1/U2/U3 closure; proposed core progression | Requirements/logical architecture change through review |
| [Enterprise service assistant](../docs/enterprise-service-assistant.md) | Reference-application goals, concepts, rules and examples, distinct from the whole Harness product | Reference requirements change |
| [E1 reference requirements](../docs/e1-requirements-review.md) | Accepted reference-application capabilities and acceptance, with scope clarification | The learner accepts a reference-requirements change |
| [E2 reference architecture](../docs/e2-logical-architecture.md) | Accepted reference responsibilities, information ownership and example, with scope clarification | The learner accepts a reference-design change |
| [E3 delivery strategy](../docs/e3-delivery-strategy.md) | Public/local environment comparison, capability coverage, proposed slices, and evidence limits | The learner reviews environment strategy and delivery scope |
| [UI Agent baseline](../docs/ui-agent-baseline.md) | Implemented local browser scope, startup, ownership, acceptance evidence and remaining limits | UI delivery or learner experience review changes |
| [Local Chinese RAG baseline](../docs/rag-local-baseline.md) | Implemented R1 operation/settings, selected GDUT sources, question specifications and verification limits; auxiliary CMRC manifest | The learner reviews this single grounded-answer slice |
| [Complete local RAG pipeline](../docs/rag-baseline-pipeline.md) | MLX model selection/downloads, Chroma, hybrid retrieval/reranking, validated answers, UI startup and baseline measurements | The end-to-end baseline or its verification changes |
| [Development showcase](../docs/development-dashboard.md) | Git-versioned presentation, module catalog, preset flow simulations, evidence and export procedure | The showcased implementation or its delivery status changes |
| [E3 RAG/context slice](../docs/e3-grounded-assistance.md) | Deferred Phase 2 RAG/context scope, accepted decisions, W1-W8 dependencies, GA acceptance and evidence limits | A concrete enhancement is resumed after UI baseline acceptance |
| [Chinese global outline](../docs/roadmap.zh-CN.md) | Chinese reading companion for the product, modules, training stages, ownership, and gates | Shared planning decisions change; task status remains in todo.md |
| [Foundation consolidation](../docs/foundation-refactor.md) | Audited runtime/CLI redundancy, structural tool isolation, supported entry points, and validation boundaries | Foundation architecture changes |
| [Architecture](../docs/architecture.md) | Current module map and execution flow | Code ownership or orchestration changes |
| [Contracts](../docs/schemas.md) | Runtime, event, tool, configuration, and storage semantics | Observable contracts change |
| [CLI release guide](../docs/cli-release.md) | Installation, distribution checks, reproducible workflows, and verification limits | Packaging or demonstration behavior changes |
| [Async runtime](../docs/async-runtime.md) | Async entry points, cancellation propagation, task/thread ownership, and concurrency limits | Async execution or ownership behavior changes |
| [Streamed responses](../docs/streaming.md) | Chunk assembly, provisional text, safe retries, and stream cleanup | Streaming contracts change |
| [Tool integrations](../docs/tool-integrations.md) | Native async tools, local MCP ownership, explicit instructions, and async CLI | Integration or resource lifecycle changes |
| [Tool recovery](../docs/tool-recovery.md) | Bounded model-directed repairs, execution safety, duplicate guards, and offline drills | Tool recovery policy or decision behavior changes |

## Historical Records

The following are complete snapshots taken before the task-document reorganization on 2026-10-16:

- [Original learning plan](archive/plan-through-2026-10-16.md).
- [Original task and verification log](archive/todo-through-2026-10-16.md).

Snapshots are historical evidence, not active instructions or current task status. Their old test counts, module names, next steps, and unchecked boxes are retained as originally recorded. Archived unresolved topics are classified in the current todo; old exercises are not silently marked complete.

## Maintenance Rules

1. Keep task IDs in one staged checklist in todo.md; do not append repeated status paragraphs to plan.md.
2. Give each implementation slice one status, dependencies, scope, and observable acceptance criteria.
3. Put reviewed requirements, design choices, and concrete assignments in chat before development. The learner leads requirements/design and accepts the results; the AI Agent implements, tests, fixes, and documents the agreed task. Link to current code and contracts instead of copying their details into task logs.
4. Record test counts as evidence for a dated checkpoint, not as timeless claims throughout the documents.
5. Preserve deferred work explicitly. Evaluation resumes only when the learner requests it.
6. Keep completed [x] tasks in their original stage alongside outstanding [ ] tasks. Do not duplicate tasks in separate completed/evidence/backlog sections. Archive detailed historical records; do not rewrite existing snapshots.
7. Keep target architecture separate from implemented runtime contracts. E0 records the draft; E1/E2 review requirements/design, and E3 plans a later slice. Capability placeholders do not authorize development, detailed workflow/API/database design, or evaluation resumption.
8. Apply the full engineering loop to one need at a time, designing only what its complete behavior requires. Deliver the UI baseline before enterprise enhancements; do not finish every subsystem design first. Keep the responsibility and review model in plan.md authoritative; do not infer that earlier learner-written-code milestones define the current collaboration policy.
9. The learner explicitly requested roadmap.zh-CN.md as the Chinese companion. Keep code, comments, and other repository documentation in English. Synchronize shared decisions across languages without duplicating task checkboxes or claiming planned capabilities are implemented.
