# Task Documents

Start with [todo.md](todo.md) for the current checkpoint and next implementation slice. Use [plan.md](plan.md) for the product direction, learning workflow, and milestone dependencies.

## Ownership

| Document | Contains | Update when |
| --- | --- | --- |
| [plan.md](plan.md) | Stable goals, collaboration rules, architectural principles, and milestone ordering | Direction or working agreements change |
| [todo.md](todo.md) | One staged checklist covering completed [x] and outstanding [ ] tasks, with dependencies and validation attached | A slice starts, is reviewed, or is accepted |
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
3. Put implementation requirements in the chat before the learner writes core code. Link to current code and contracts instead of copying their details into task logs.
4. Record test counts as evidence for a dated checkpoint, not as timeless claims throughout the documents.
5. Preserve deferred work explicitly. Evaluation resumes only when the learner requests it.
6. Keep completed [x] tasks in their original stage alongside outstanding [ ] tasks. Do not duplicate tasks in separate completed/evidence/backlog sections. Archive detailed historical records; do not rewrite existing snapshots.
