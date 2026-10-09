# Agent Harness Learning Plan

## Objective

Build a Python agent product from first principles while developing the ability to explain, implement, test, debug, and operate each component independently. Conversations use Chinese; code, comments, and repository documentation use English.

## Mentoring Workflow

1. Explain the mechanism and relevant tradeoffs.
2. Assign a small exercise with observable acceptance criteria.
3. The mentor provides complete reference files in conversation; the learner transcribes them and independently implements core behavior.
4. The mentor reviews correctness, failure handling, and maintainability.
5. Verify behavior and record lessons before adding complexity.

Provide schemas, configuration, directory setup, adapter boilerplate, and test scaffolding as one complete file at a time, with concise explanations. Transcription and recall are the learner's preferred practice for routine patterns. For core agent behavior, use hints before complete solutions unless requested otherwise. Do not edit files without explicit authorization. After the initial repository snapshot, the learner makes subsequent commits manually. Completion requires understanding as well as working code. Do not claim performance or reliability without measured evidence.

Core exercises cover loop termination, tool dispatch and validation, error recovery, state persistence, cancellation, execution budgets, and evaluation. These are engineering topics to practice and discuss; interview frequency varies by role and employer.

## Proposed Product

A Python repository assistant that first inspects code and answers questions with file references, then learns to make controlled edits and validate them with tests.

## Current Checkpoint

The initial fake-model loop was implemented and reviewed during mentoring. The current `src/agent_harness/` package contains a DeepSeek adapter, a shared tool registry, and Bash/read handlers. Installed-package imports and tool discovery have been verified. The real-model loop, dispatcher, and evaluation runner remain to be implemented. The earlier fake-model implementation and test files are not included in this snapshot.

## Architecture Decisions

- Start with a deterministic fake model to isolate orchestration from API setup.
- Add a real model through a small adapter after the loop works.
- Use explicit messages, tool calls, tool results, and termination reasons.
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
