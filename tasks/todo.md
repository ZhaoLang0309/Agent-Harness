# Stage 1: Minimal Agent Loop

## Current Source Snapshot

The tasks below preserve the original teaching sequence. The learner completed and reviewed a minimal loop before moving to real tools. Its source and tests are no longer present in this snapshot.

The next active exercise is to implement `execute_tool_call()` and `run_agent()` in `src/agent_loop.py` using the DeepSeek adapter and discovered Bash/read tools.

Acceptance criteria for the next exercise:

- [ ] Resolve mixed `tool_registry` and `src.tool_registry` imports so all tools use one registry instance.
- [ ] Each assistant tool call receives a matching tool-result message.
- [ ] Multiple tool calls in one response are handled before the next model request.
- [ ] Expected parsing, argument, filesystem, and timeout errors become tool feedback.
- [ ] Model-call limits and incomplete responses have explicit termination reasons.
- [ ] Offline checks pass before running a real repository-inspection task.

## Mentor-Supplied Foundation

The schema definitions, typed loop adaptation, and behavioral test scaffold are provided directly. Earlier design and loop tasks below remain learning checkpoints; manual transcription is not required. The learner has already written the first working loop.

The next hands-on exercise is the real-model loop described above. Error schemas are defined, but the dispatcher does not yet produce error feedback.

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
