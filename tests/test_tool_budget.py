import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness.agent_loop import run_agent
from agent_harness.event import RunFinishedEvent, ToolFinishedEvent, ToolStartedEvent
from agent_harness.tool_registry import ToolContext, registry, discover_tools


def response(*call_ids: str, incomplete: bool = False) -> ChatCompletion:
    message = {"role": "assistant", "content": None if call_ids else "Done"}
    if call_ids:
        message["tool_calls"] = [
            {"id": call_id, "type": "function", "function": {
                "name": "read", "arguments": '{"path":"missing.txt"}',
            }}
            for call_id in call_ids
        ]
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": (
            "length" if incomplete else "tool_calls" if call_ids else "stop"
        ), "message": message}],
    )


def setUpModule() -> None:
    discover_tools()


class ToolBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))
        self.model = Mock()
        self.events = []

    def run_script(self, responses, *, budget=2, steps=10):
        self.model.generate.side_effect = responses
        return run_agent(
            limits=RunLimits(max_tool_calls=budget, max_steps=steps),
            system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect files.", model=self.model, context=self.context,
              on_event=self.events.append,
        )

    def assert_final_counts(self, result, model_calls, tool_calls):
        self.assertEqual(result.model_calls, model_calls)
        self.assertEqual(result.tool_calls, tool_calls)
        self.assertEqual(self.model.generate.call_count, model_calls)
        finished = [event for event in self.events if isinstance(event, RunFinishedEvent)]
        self.assertEqual(len(finished), 1)
        self.assertIs(self.events[-1], finished[0])
        self.assertEqual(finished[0].model_calls, model_calls)
        self.assertEqual(finished[0].tool_calls, tool_calls)
        self.assertEqual(finished[0].termination_reason, result.termination_reason)

    def test_oversized_batch_is_rejected_without_partial_execution(self) -> None:
        with patch("agent_harness.agent_loop.execute_tool_call") as dispatch:
            result = self.run_script([response("call_1", "call_2", "call_3")], steps=1)
        dispatch.assert_not_called()
        self.assertEqual(result.termination_reason, "tool_budget_exceeded")
        self.assertIsNone(result.answer)
        self.assert_final_counts(result, 1, 0)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_response", "run_finished"])
        self.assertEqual([message["role"] for message in result.messages],
                         ["system", "user", "assistant", "tool", "tool", "tool"])
        for message, call_id in zip(result.messages[-3:], ["call_1", "call_2", "call_3"]):
            self.assertEqual(message["tool_call_id"], call_id)
            payload = json.loads(message["content"])
            self.assertFalse(payload["success"])
            self.assertEqual(payload["error"]["code"], "tool_budget_exceeded")
            self.assertIn("3", payload["error"]["message"])
            self.assertIn("2", payload["error"]["message"])

    def test_failed_attempts_consume_budget_but_final_answer_is_allowed(self) -> None:
        result = self.run_script([response("call_1"), response("call_2"), response()])
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.answer, "Done")
        self.assert_final_counts(result, 3, 2)
        observations = [json.loads(message["content"]) for message in result.messages
                        if message["role"] == "tool"]
        self.assertEqual([item["error"]["code"] for item in observations],
                         ["file_not_found", "file_not_found"])

    def test_batch_uses_remaining_budget_after_previous_attempt(self) -> None:
        result = self.run_script([response("call_1"), response("call_2", "call_3")])
        self.assertEqual(result.termination_reason, "tool_budget_exceeded")
        self.assert_final_counts(result, 2, 1)
        started = [event.call_id for event in self.events if isinstance(event, ToolStartedEvent)]
        finished = [event.call_id for event in self.events if isinstance(event, ToolFinishedEvent)]
        self.assertEqual(started, ["call_1"])
        self.assertEqual(finished, ["call_1"])
        self.assertEqual([json.loads(message["content"])["error"]["code"]
                          for message in result.messages if message["role"] == "tool"],
                         ["file_not_found", "tool_budget_exceeded", "tool_budget_exceeded"])

    def test_request_after_exact_exhaustion_is_rejected(self) -> None:
        result = self.run_script([response("call_1", "call_2"), response("call_3")])
        self.assertEqual(result.termination_reason, "tool_budget_exceeded")
        self.assert_final_counts(result, 2, 2)
        self.assertEqual(sum(isinstance(event, ToolStartedEvent) for event in self.events), 2)
        self.assertEqual(json.loads(result.messages[-1]["content"])["error"]["code"],
                         "tool_budget_exceeded")

    def test_model_limit_stops_without_an_extra_request(self) -> None:
        result = self.run_script([response("call_1", "call_2")], steps=1)
        self.assertEqual(result.termination_reason, "max_steps_exceeded")
        self.assert_final_counts(result, 1, 2)

    def test_completion_without_tools_uses_no_budget(self) -> None:
        result = self.run_script([response()], budget=1)
        self.assertEqual(result.termination_reason, "completed")
        self.assert_final_counts(result, 1, 0)

    def test_incomplete_response_keeps_previous_attempt_count(self) -> None:
        result = self.run_script([response("call_1"), response("call_2", incomplete=True)])
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assert_final_counts(result, 2, 1)

    def test_invalid_budget_is_rejected_before_requests_or_events(self) -> None:
        for budget in [0, -1, True, False, 1.5, "2", None]:
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                self.run_script([], budget=budget)
        self.model.generate.assert_not_called()
        self.assertEqual(self.events, [])
