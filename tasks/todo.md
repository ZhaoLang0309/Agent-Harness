# Stage 1: Minimal Agent Loop

## Current Source Snapshot

The tasks below preserve the original teaching sequence. The learner completed and reviewed a minimal loop before moving to real tools. Its source and tests are no longer present in this snapshot.

`execute_tool_call()` and `run_agent()` are implemented in `src/agent_harness/agent_loop.py` and have passed focused offline checks. The loop now depends on the `ChatModel` protocol. Four offline tests are now preserved in `tests/test_agent_loop.py`. The CLI is implemented and covered by nine additional offline tests. The first live repository-inspection task completed with the expected README heading and path after two model calls, based on learner-provided CLI output; further failure and multi-tool coverage remains pending.

Acceptance criteria for the next exercise:

- [x] Use consistent `agent_harness.*` imports so all tools share one registry instance.
- [x] Implement serialized tool success and expected-error feedback in the dispatcher.
- [x] Normalize the empty-name error code to `unknown_tool`.
- [x] Verify successful calls, malformed JSON, missing/extra arguments, filesystem errors, mocked timeouts, and exactly-once failure execution offline.
- [x] Each supported tool call in a valid tool response receives a matching tool-result message.
- [x] Multiple tool calls in one response are handled before the next model request.
- [x] Expected parsing, argument, filesystem, and timeout errors become tool feedback.
- [x] Model-call limits and incomplete responses have explicit termination reasons.
- [x] Offline checks pass before running a real repository-inspection task.
- [x] Generate tool declarations once per run and reject unsupported tool types explicitly.
- [x] Define a model protocol and remove the loop's concrete provider dependency.
- [x] Preserve direct completion, last-step tool execution, and a tool round trip with request-history snapshots in offline tests.
- [x] Preserve refusal to execute truncated tool calls in an offline test.
- [ ] Preserve additional incomplete-response, multi-tool, and expected-error cases in offline tests.
- [x] Extract shared workspace-file resolution and verify read pagination and path boundaries.
- [x] Implement the exact-text edit tool for an existing workspace file.
- [x] Verify deletion, overlapping-match rejection, no-op writes, newline preservation, atomic-write cleanup, and agent edit dispatch offline.
- [x] Verify a live edit task in a disposable workspace from learner-reported results: read, edit, read; Status changed from draft to ready.
- [x] Compare the original snapshot immediately before replacement; preserve detected external changes and clean temporary files.
- [x] Classify conflicts, missing files, and permission errors separately; verify scripted-model reread/edit recovery and its step limit.
- [ ] Evaluate real-model conflict recovery on controlled tasks.
- [ ] Address the remaining race between the final check and replacement if stronger concurrency guarantees are needed.
- [x] Add an agent CLI with offline argument, output, exit-code, and cleanup tests.
- [x] Verify a live README-heading task from learner-provided CLI output (completed; two model calls).
- [x] Expose correlated model/tool lifecycle events through a callback and CLI stderr.
- [x] Verify CLI tracing with a fake model and a real temporary-file read.
- [x] Verify a live CLI trace: read success on step 1, second model request, completion, and matching run/call IDs.

## Mentor-Supplied Foundation

The schema definitions, typed loop adaptation, and behavioral test scaffold are provided directly. Earlier design and loop tasks below remain learning checkpoints; manual transcription is not required. The learner has already written the first working loop.

The host now records assistant messages and matching tool feedback before continuing the loop. Verification includes 80 passing persistent offline tests and additional temporary offline scripts using fake models; it did not make API requests. The remaining work is listed above.

## Task 1: Define the Execution Contract

**Description:** Write a short English design note describing the messages exchanged by a model, the host loop, and a tool. Use the example request: "Add 17 and 25 using the add tool."

**Acceptance criteria:**
- [ ] Describe final-answer and tool-call responses, including tool name, arguments, and call ID.
- [ ] Show the ordered history from user request through tool result to final answer.
- [ ] Explain who executes tools and how the loop terminates.

**Verification:** Walk through the example and explain why another model call is needed after tool execution.

**Dependencies:** None.

**Files likely touched:** `docs/agent-loop.md`.

**Estimated scope:** Small.

## Task 2: Implement a Deterministic Tool Round Trip

**Description:** Implement a fake model, an `add` tool, and a host loop. The fake model first requests addition and then produces a final answer from the tool result in history. No external API is required.

**Acceptance criteria:**
- [ ] The host dispatches the fake model's tool call and records its result with the matching call ID.
- [ ] The next fake-model response reads the recorded result and produces `42`.
- [ ] Final output includes a termination reason and model-call count.

**Verification:** Run the CLI example and inspect the ordered messages; change the arguments and verify that the answer changes.

**Dependencies:** Task 1.

**Files likely touched:** `main.py`.

**Estimated scope:** Small.

## Task 3: Bound Execution and Expose Failures

**Description:** Add a maximum model-call count and explicit handling for unknown tool names and invalid addition arguments. Choose and document whether tool errors end the run or become tool-result messages.

**Acceptance criteria:**
- [ ] A fake model that always requests a tool stops at the configured limit, without an extra model call.
- [ ] Unknown tools and invalid arguments produce explicit failures under the documented policy.
- [ ] Focused automated tests cover successful completion, the call limit, and both error cases.

**Verification:** Run the focused test suite and explain the off-by-one boundary for the limit.

**Dependencies:** Task 2.

**Files likely touched:** `main.py`, `tests/test_agent_loop.py`, `pyproject.toml`.

**Estimated scope:** Medium.

## Checkpoint: Explain and Demonstrate

- [ ] Explain the difference between a model response, a tool call, and host execution.
- [ ] Demonstrate successful completion and bounded failure.
- [ ] Review the implementation with the mentor before adding a real model API.
- [ ] Confirm the next product slice and provider setup.

## Current Exercise: Tool Execution Budget

- [x] Validate an independent positive-integer `max_tool_calls` limit.
- [x] Reject an oversized batch in full with matching failure messages and an explicit termination reason.
- [x] Count dispatcher attempts, including expected failures, and preserve the count in run outcomes and final events.
- [x] Allow final-answer requests after exact budget exhaustion, within the model-step limit.
- [x] Expose `--max-tool-calls` and verify offline budget boundaries.
- [x] Include both model-call and tool-call counts in a readable CLI summary; all 80 offline tests pass.

## Checkpoint: Caller-Owned Runtime Configuration

- [x] Require a validated caller-supplied system prompt.
- [x] Use the supplied registry for both declarations and dispatch.
- [x] Move built-in discovery and the default prompt to CLI assembly.
- [x] Verify empty registries, same-name handlers in independent registries, unavailable tools, and invalid prompts offline.
- [x] Verify client cleanup if CLI discovery fails.
- [x] Pass all 80 offline tests without API requests.
- [ ] Design generic evaluation cases and graders after stabilizing the runtime interface; the read-specific module is deferred.
