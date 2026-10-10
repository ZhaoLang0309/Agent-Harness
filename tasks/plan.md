# Agent Harness Learning Plan

## Objective

Build a Python agent product from first principles while developing the ability to explain, implement, test, debug, and operate each component independently. Conversations use Chinese; code, comments, and repository documentation use English.

## Mentoring Workflow

1. Explain the mechanism and relevant tradeoffs.
2. Assign a small exercise with observable acceptance criteria.
3. The mentor provides complete reference files in conversation; the learner transcribes them and independently implements core behavior.
4. The mentor reviews correctness, failure handling, and maintainability.
5. Verify behavior and record lessons before adding complexity.

Provide schemas, configuration, directory setup, and adapter boilerplate as one complete file at a time, with concise explanations. The mentor writes, maintains, and executes tests directly; the learner focuses on agent implementation and understanding the tested behavior. Split core exercises into small tasks, explicitly identify needed helper functions, and give progressive hints. Transcription and recall are the learner's preferred practice for routine patterns. For core agent behavior, use hints before complete solutions unless requested otherwise. Do not edit files without explicit authorization. After the initial repository snapshot, the learner makes subsequent commits manually. Completion requires understanding as well as working code. Do not claim performance or reliability without measured evidence.

Core exercises cover loop termination, tool dispatch and validation, error recovery, state persistence, cancellation, execution budgets, and evaluation. These are engineering topics to practice and discuss; interview frequency varies by role and employer.

## Proposed Product

A Python repository assistant that first inspects code and answers questions with file references, then learns to make controlled edits and validate them with tests.

## Current Checkpoint

The current package contains a DeepSeek adapter, a shared tool registry, Bash/read handlers, a dispatcher, and a synchronous bounded agent loop using the `ChatModel` protocol. Installed-package imports and tool discovery have been verified. Offline checks cover dispatch errors, message conversion, multiple tool calls, tool-error feedback, completed and incomplete responses, step limits, generating tool declarations once per run, and using a fake model without inheritance. These checks made no API requests. Four cases are now preserved in `tests/test_agent_loop.py`: direct completion, tool execution on the last allowed step, a tool round trip that verifies request-time history snapshots, and refusing to execute truncated tool calls. The remaining cases still need persistent tests. The agent CLI is implemented, with nine additional offline tests for arguments, output, exit codes, and client cleanup. All 51 persistent tests pass, including lifecycle events and CLI trace integration. On 2026-10-10, learner-provided CLI output showed a live README-heading task completed with the expected heading and file reference after two model calls. This is a single smoke check, not a reliability evaluation. Correlated lifecycle events are implemented and displayed by the CLI, with offline ordering and integration checks. Learner-provided live tracing confirmed a successful read on step 1 followed by a second model request and normal completion, with consistent run and call IDs. Exact-text editing is implemented and tested offline, including atomic replacement, no-op edits, deletion, and ambiguous-match rejection. A live edit task and concurrent-change detection remain pending; the evaluation runner remains pending. The earlier fake-model implementation and test files are not included in this snapshot.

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
- Whether repository assistance matches the learner's preferred product domain.

These questions do not block the first deterministic exercise.
