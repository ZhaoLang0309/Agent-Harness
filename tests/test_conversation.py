import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness.agent_loop import AgentRun, run_agent
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.tools.read import ReadArguments, read


PROMPT = "Answer using workspace observations."


def completion(*, read_file=False, answer="Done") -> ChatCompletion:
    message = {"role": "assistant", "content": None if read_file else answer}
    if read_file:
        message["tool_calls"] = [{
            "id": "call_read", "type": "function",
            "function": {"name": "read", "arguments": '{"path":"notes.txt"}'},
        }]
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": "tool_calls" if read_file else "stop",
                  "message": message}],
    )


class ConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))
        (self.context.workspace / "notes.txt").write_text("Status: draft.\n", encoding="utf-8")
        self.registry = ToolRegistry()
        self.registry.register(
            name="read", description="Read a workspace file.",
            arguments_model=ReadArguments,
        )(read)

    def run_turn(self, model, *, previous=None, events=None):
        return run_agent(
            limits=RunLimits(max_steps=2, max_tool_calls=1),
            user_input="What is its status?", model=model, context=self.context,
            system_prompt=PROMPT, tool_registry=self.registry,
              previous_run=previous, on_event=events,
        )

    def first_turn(self):
        model = Mock()
        model.generate.side_effect = [completion(read_file=True), completion(answer="Status: draft.")]
        events = []
        return self.run_turn(model, events=events.append), events

    def test_second_turn_retains_history_and_resets_budgets_and_events(self) -> None:
        first, first_events = self.first_turn()
        snapshot = deepcopy(first.messages)
        requests = []
        responses = iter([completion(read_file=True), completion(answer="Still draft.")])
        model = Mock()

        def generate(messages, *, tools):
            requests.append(deepcopy(messages))
            return next(responses)

        model.generate.side_effect = generate
        events = []
        second = self.run_turn(model, previous=first, events=events.append)
        self.assertEqual(requests[0], snapshot + [{"role": "user", "content": "What is its status?"}])
        self.assertEqual([message["role"] for message in requests[0]],
                         ["system", "user", "assistant", "tool", "assistant", "user"])
        self.assertEqual(first.messages, snapshot)
        self.assertEqual(second.termination_reason, "completed")
        self.assertEqual((second.model_calls, second.tool_calls), (2, 1))
        self.assertEqual((first.model_calls, first.tool_calls), (2, 1))
        self.assertEqual([event.step for event in events if event.kind == "model_request"], [1, 2])
        self.assertNotEqual(events[0].run_id, first_events[0].run_id)
        self.assertEqual(events[-1].tool_calls, 1)

    def test_nested_history_is_copied(self) -> None:
        first, _ = self.first_turn()
        snapshot = deepcopy(first.messages)
        model = Mock()
        model.generate.return_value = completion()
        second = self.run_turn(model, previous=first)
        second.messages[2]["tool_calls"][0]["function"]["arguments"] = "{}"
        second.messages[3]["content"] = "Changed observation"
        self.assertEqual(first.messages, snapshot)

    def test_model_exception_does_not_mutate_previous_history(self) -> None:
        first, _ = self.first_turn()
        snapshot = deepcopy(first.messages)
        model = Mock()
        model.generate.side_effect = RuntimeError("Model unavailable")
        with self.assertRaisesRegex(RuntimeError, "Model unavailable"):
            self.run_turn(model, previous=first)
        self.assertEqual(first.messages, snapshot)

    def test_unfinished_runs_are_rejected_before_events_or_requests(self) -> None:
        for reason in ["max_steps_exceeded", "model_incomplete", "tool_budget_exceeded"]:
            with self.subTest(reason=reason):
                previous = AgentRun(None, reason, 1, [{"role": "system", "content": PROMPT}])
                model, events = Mock(), []
                with self.assertRaises(ValueError):
                    self.run_turn(model, previous=previous, events=events.append)
                model.generate.assert_not_called()
                self.assertEqual(events, [])

    def test_empty_or_inconsistent_history_is_rejected_with_value_error(self) -> None:
        cases = [
            [],
            [{"role": "user", "content": PROMPT}],
            [{"role": "system", "content": "Different prompt"}],
            [{"role": "system"}],
        ]
        for messages in cases:
            with self.subTest(messages=messages):
                previous = AgentRun("Done", "completed", 1, messages)
                model, events = Mock(), []
                with self.assertRaises(ValueError):
                    self.run_turn(model, previous=previous, events=events.append)
                model.generate.assert_not_called()
                self.assertEqual(events, [])
