# Task Documents

Start with [todo.md](todo.md) for the current checkpoint and next requirements/design task. Use [plan.md](plan.md) for direction, working agreements, and learning gates. The next stage is an enterprise internal service assistant, beginning with top-level requirements and logical design rather than immediate implementation.

## Ownership

| Document | Contains | Update when |
| --- | --- | --- |
| [plan.md](plan.md) | Stable goals, collaboration rules, architectural principles, and milestone ordering | Direction or working agreements change |
| [todo.md](todo.md) | One staged checklist covering completed [x] and outstanding [ ] tasks, with dependencies and validation attached | A slice starts, is reviewed, or is accepted |
| [Enterprise service assistant](../docs/enterprise-service-assistant.md) | Target business goals, concepts, logical responsibilities, information flow, extension approach, and Harness reuse/gaps | Requirements or target logical architecture change |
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
8. Apply the full engineering loop to each module while delivering and testing complete cross-module behaviors. Keep the responsibility and review model in plan.md authoritative; do not infer that earlier learner-written-code milestones define the current collaboration policy.
9. The learner explicitly requested roadmap.zh-CN.md as the Chinese companion. Keep code, comments, and other repository documentation in English. Synchronize shared decisions across languages without duplicating task checkboxes or claiming planned capabilities are implemented.
