import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness.agent_loop import AgentRun, run_agent
from agent_harness.run_state import RunState
from agent_harness.cli import print_event
from agent_harness.event import (
    AgentEvent, ModelRequestEvent, ToolStartedEvent, ToolFinishedEvent, RunFinishedEvent,
)
from agent_harness.tool_registry import ToolContext, registry, discover_tools


def completion(*, tool_call: bool = False) -> ChatCompletion:
    message = {"role": "assistant", "content": "Done"}
    if tool_call:
        message = {
            "role": "assistant",
            "tool_calls": [{
                "id": "call_001", "type": "function",
                "function": {"name": "missing_tool", "arguments": "{}"},
            }],
        }
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{
            "index": 0,
            "finish_reason": "tool_calls" if tool_call else "stop",
            "message": message,
        }],
    )


def setUpModule() -> None:
    discover_tools()


class EventTests(unittest.TestCase):
    def test_all_normal_exits_emit_one_matching_final_event(self) -> None:
        incomplete = completion()
        incomplete.choices[0].finish_reason = "length"
        cases = [
            ("completed", [completion()], 1, ["model_request", "model_response", "run_finished"]),
            ("model_incomplete", [incomplete], 1, ["model_request", "model_response", "run_finished"]),
            ("max_steps_exceeded", [completion(tool_call=True)], 1,
             ["model_request", "model_response", "tool_started", "tool_finished", "run_finished"]),
            ("completed", [completion(tool_call=True), completion()], 2,
             ["model_request", "model_response", "tool_started", "tool_finished", "model_request", "model_response", "run_finished"]),
        ]
        for expected_reason, responses, limit, expected_kinds in cases:
            with self.subTest(reason=expected_reason, limit=limit):
                events: list[AgentEvent] = []
                model = Mock()
                model.generate.side_effect = responses
                with TemporaryDirectory() as directory:
                    result = run_agent(
                        limits=RunLimits(max_steps=limit),
                        system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                        context=ToolContext(workspace=Path(directory)),
                         on_event=events.append,
                    )
                self.assertEqual(result.termination_reason, expected_reason)
                self.assertEqual([event.kind for event in events], expected_kinds)
                final_events = [event for event in events if isinstance(event, RunFinishedEvent)]
                self.assertEqual(len(final_events), 1)
                self.assertIs(events[-1], final_events[0])
                self.assertEqual(final_events[0].termination_reason, result.termination_reason)
                self.assertEqual(final_events[0].model_calls, result.model_calls)
                self.assertTrue(all(event.run_id == events[0].run_id for event in events))
                self.assertEqual(model.generate.call_count, limit)

    def test_finish_helper_emits_result_fields_and_preserves_identity(self) -> None:
        for reason in ["completed", "model_incomplete", "max_steps_exceeded"]:
            with self.subTest(reason=reason):
                result = AgentRun(
                    answer="Done" if reason == "completed" else None,
                    termination_reason=reason, model_calls=2,
                    messages=[{"role": "user", "content": "Inspect files."}],
                )
                events: list[AgentEvent] = []
                state = RunState(
                    messages=result.messages, model_calls=2,
                    run_id="run_001", on_event=events.append,
                )
                returned = state.finish(reason, answer=result.answer)
                self.assertIs(returned.messages, result.messages)
                self.assertEqual(returned.answer, result.answer)
                self.assertEqual(returned.termination_reason, result.termination_reason)
                self.assertEqual(events, [RunFinishedEvent(
                    run_id="run_001", model_calls=2, termination_reason=reason, usage=state.usage,
                )])
                self.assertEqual(result.messages, [
                    {"role": "user", "content": "Inspect files."},
                ])

    def test_finish_without_callback_preserves_history_and_usage(self) -> None:
        state = RunState(messages=[], model_calls=1, run_id="run_001")
        returned = state.finish("completed", answer="Done")
        self.assertIs(returned.messages, state.messages)
        self.assertIs(returned.usage, state.usage)
        self.assertEqual(returned.answer, "Done")

    def test_started_events_precede_each_tool_execution(self) -> None:
        response = ChatCompletion(
            id="offline", object="chat.completion", created=0, model="fake-model",
            choices=[{
                "index": 0, "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "tool_calls": [
                        {"id": "call_001", "type": "function", "function": {
                            "name": "missing_tool", "arguments": "{}",
                        }},
                        {"id": "call_002", "type": "function", "function": {
                            "name": "read", "arguments": '{"path":"README.md"}',
                        }},
                    ],
                },
            }],
        )
        events: list[AgentEvent] = []
        order: list[str] = []

        def observe(event: AgentEvent) -> None:
            events.append(event)
            if isinstance(event, ToolStartedEvent):
                order.append(f"started:{event.call_id}")
            elif isinstance(event, ToolFinishedEvent):
                order.append(f"finished:{event.call_id}")
                history = model.generate.call_args.kwargs["messages"]
                self.assertEqual(history[-1]["role"], "tool")
                self.assertEqual(history[-1]["tool_call_id"], event.call_id)

        def execute(*, call_id, name, arguments_json, context, tool_registry, permission_policy=None, recovery_state=None):
            self.assertIsNone(permission_policy)
            self.assertIsNone(recovery_state)
            order.append(f"execute:{call_id}")
            payload = {"success": True, "result": {}}
            if name == "missing_tool":
                payload = {"success": False, "error": {
                    "code": "unknown_tool", "message": "Unknown tool",
                }}
            return {"role": "tool", "tool_call_id": call_id,
                    "content": json.dumps(payload)}

        model = Mock()
        model.generate.return_value = response
        with TemporaryDirectory() as directory:
            with patch("agent_harness.agent_loop.execute_tool_call", side_effect=execute) as dispatch:
                result = run_agent(
                    limits=RunLimits(max_steps=1),
                    system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                    context=ToolContext(workspace=Path(directory)),
                     on_event=observe,
                )
        self.assertEqual(order, [
            "started:call_001", "execute:call_001", "finished:call_001",
            "started:call_002", "execute:call_002", "finished:call_002",
        ])
        started = [event for event in events if isinstance(event, ToolStartedEvent)]
        self.assertEqual([event.step for event in started], [1, 1])
        self.assertEqual([event.name for event in started], ["missing_tool", "read"])
        self.assertTrue(all(event.run_id == events[0].run_id for event in started))
        finished = [event for event in events if isinstance(event, ToolFinishedEvent)]
        self.assertEqual([event.success for event in finished], [False, True])
        self.assertEqual([event.call_id for event in finished], ["call_001", "call_002"])
        self.assertEqual([event.step for event in finished], [1, 1])
        self.assertEqual([event.name for event in finished], ["missing_tool", "read"])
        self.assertTrue(all(event.run_id == events[0].run_id for event in finished))
        self.assertEqual(dispatch.call_count, 2)
        self.assertEqual(result.termination_reason, "max_steps_exceeded")
        self.assertEqual([message["tool_call_id"] for message in result.messages[-2:]],
                         ["call_001", "call_002"])

    def test_unexpected_tool_error_emits_started_but_not_finished(self) -> None:
        events: list[AgentEvent] = []
        model = Mock()
        model.generate.return_value = completion(tool_call=True)
        with TemporaryDirectory() as directory:
            with patch("agent_harness.agent_loop.execute_tool_call",
                       side_effect=RuntimeError("Unexpected tool error")) as dispatch:
                with self.assertRaisesRegex(RuntimeError, "Unexpected tool error"):
                    run_agent(
                        limits=RunLimits(),
                        system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                        context=ToolContext(workspace=Path(directory)),
                        on_event=events.append,
                    )
        self.assertEqual(sum(isinstance(event, ToolStartedEvent) for event in events), 1)
        self.assertFalse(any(isinstance(event, ToolFinishedEvent) for event in events))
        self.assertFalse(any(isinstance(event, RunFinishedEvent) for event in events))
        dispatch.assert_called_once()
        model.generate.assert_called_once()

    def test_truncated_response_emits_no_started_events(self) -> None:
        response = completion(tool_call=True)
        response.choices[0].finish_reason = "length"
        events: list[AgentEvent] = []
        model = Mock()
        model.generate.return_value = response
        with TemporaryDirectory() as directory:
            with patch("agent_harness.agent_loop.execute_tool_call") as dispatch:
                result = run_agent(
                    limits=RunLimits(max_steps=2),
                    system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                    context=ToolContext(workspace=Path(directory)),
                     on_event=events.append,
                )
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertFalse(any(isinstance(event, ToolStartedEvent) for event in events))
        dispatch.assert_not_called()
        model.generate.assert_called_once()

    def test_request_events_precede_calls_and_share_run_id(self) -> None:
        events: list[ModelRequestEvent] = []
        order: list[str] = []
        responses = iter([completion(tool_call=True), completion()])

        def observe(event: AgentEvent) -> None:
            if isinstance(event, ModelRequestEvent):
                events.append(event)
                order.append(f"event:{event.step}")

        def generate(messages, *, tools):
            order.append(f"request:{len(events)}")
            return next(responses)

        model = Mock()
        model.generate.side_effect = generate
        with TemporaryDirectory() as directory:
            result = run_agent(
                limits=RunLimits(max_steps=2),
                system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                context=ToolContext(workspace=Path(directory)),
                 on_event=observe,
            )
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(order, ["event:1", "request:1", "event:2", "request:2"])
        self.assertEqual([event.step for event in events], [1, 2])
        self.assertTrue(events[0].run_id)
        self.assertEqual(events[0].run_id, events[1].run_id)
        self.assertEqual(model.generate.call_count, 2)

    def test_separate_runs_have_distinct_ids(self) -> None:
        events: list[AgentEvent] = []
        model = Mock()
        model.generate.return_value = completion()
        with TemporaryDirectory() as directory:
            context = ToolContext(workspace=Path(directory))
            for _ in range(2):
                run_agent(
                    limits=RunLimits(),
                    system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=model,
                    context=context, on_event=events.append,
                )
        requests = [event for event in events if isinstance(event, ModelRequestEvent)]
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(requests[0].run_id, requests[1].run_id)

    def test_invalid_input_emits_no_events_or_requests(self) -> None:
        events: list[AgentEvent] = []
        model = Mock()
        with TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                run_agent(
                    limits=RunLimits(),
                    system_prompt="You are a helpful assistant.", tool_registry=registry, user_input=" ", model=model,
                    context=ToolContext(workspace=Path(directory)),
                    on_event=events.append,
                )
        self.assertEqual(events, [])
        model.generate.assert_not_called()

    def test_print_event_writes_json_to_stderr(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            print_event(ModelRequestEvent(run_id="run_001", step=1))
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(json.loads(stderr.getvalue()), {
            "kind": "model_request", "run_id": "run_001", "step": 1, "attempt": 1,
        })
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
