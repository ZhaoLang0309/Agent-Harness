# Agent Harness Product and Learning Plan

## Objective

Build a usable, general-purpose open-source Python agent and learn to explain, implement, test, debug, and operate its components independently. The project should demonstrate agent engineering skills as a portfolio and resume project.

The learner is a graduate student with Python and machine-learning experience. Conversations use Chinese; code, comments, and repository documentation use English.

## Product Scope

The product is a reusable runtime with configurable prompts, caller-supplied tool registries, a small model adapter, and a practical CLI. Repository inspection and editing are the initial workflows; the runtime should support other domains through caller-supplied configuration.

Finish a usable CLI release before optional service work. Add abstractions, infrastructure, or dependencies only when a concrete behavior needs them.

## Collaboration

1. Assign one complete, observable behavior at a time. Explain its mechanism and tradeoffs.
2. State the involved files, helper functions, interfaces, and acceptance criteria before implementation. Present concrete engineering tasks directly in the chat.
3. The learner designs and writes Agent core behavior, including context decisions, tool orchestration, execution state, and recovery policies. The mentor reviews it, writes and runs offline tests, and maintains English documentation.
4. Use concrete assignments and progressive hints for Agent core exercises. For general engineering infrastructure, the mentor provides complete reference files in chat code blocks and the learner manually transcribes them. Do not write that product code into the workspace unless explicitly requested, or create temporary reference files.
5. The mentor may directly implement changes when the learner explicitly requests it, including refactors.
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
| 7 | MCP and reusable instructions | P10a-P10b | A real tool round trip, explicit connection ownership, and documented instruction precedence |
| 8 | Bounded delegation | P11 | Isolated child history with aggregate budgets and propagated cancellation |
| 9 | Optional service interface | P12 | Isolated runs, ownership, admission limits, and disconnect behavior |
| Separate track | Reproducible evaluation | P13 | Resume only on learner request; versioned cases, graders, and measured baselines |

Observability, recovery, controlled execution, and context management support the CLI release. Async ownership precedes streaming and long-lived MCP connections. Delegation depends on reliable cancellation, execution limits, and the model/MCP foundations listed in todo.md. The service is optional. Progress on any milestone does not automatically resume evaluation.

## Learning Risks

| Risk | Working response |
| --- | --- |
| Transcribing without understanding | Ask the learner to predict behavior and explain the implementation |
| Frameworks hiding agent mechanisms | Keep the core loop and ownership boundaries visible |
| Infrastructure growing before useful behavior | Complete one user-visible path before expanding scope |
| Unbounded execution or tool access | Introduce explicit execution budgets, policy, and isolation |
| Demonstrations overstating reliability | Keep smoke checks distinct from repeatable measurements |

## Open Planning Questions

- Weekly time available and target interview timeline.
- Budget for learner-run DeepSeek API checks.
- Additional task domains beyond the P8 repository-editing and CSV-analysis demonstrations.

These questions do not block the current implementation queue. Earlier decisions and dated evidence remain available in the [archived plan](archive/plan-through-2026-10-16.md).
