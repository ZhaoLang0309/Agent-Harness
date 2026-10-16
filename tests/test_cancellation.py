import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.run_state import RunState
from agent_harness.config import RunLimits
from agent_harness.event import RunFinishedEvent, ToolFinishedEvent
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


def completion(*ids, finish_reason=None):
    message = {"role": "assistant", "content": None if ids else "Done"}
    if ids:
        message["tool_calls"] = [
            {"id": call_id, "type": "function", "function": {"name": "observe", "arguments": "{}"}}
            for call_id in ids
        ]
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": finish_reason or ("tool_calls" if ids else "stop"),
                  "message": message}],
    )


class CancellationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))
        self.cancel = Event()
        self.events = []
        self.model = Mock()
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"observed": True})
        self.registry.register(name="observe", description="Observe", arguments_model=ToolArguments)(self.handler)

    def execute(self, *, steps=3, on_event=None, token=True):
        return run_agent(
            user_input="Observe.", system_prompt="Use tools when needed.",
            model=self.model, context=self.context, tool_registry=self.registry,
            limits=RunLimits(max_steps=steps),
            cancel_event=self.cancel if token else None,
            on_event=on_event or self.events.append,
        )

    def assert_cancelled(self, result, *, models, tools, skipped):
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertIsNone(result.answer)
        self.assertEqual((result.model_calls, result.tool_calls), (models, tools))
        self.assertEqual(self.model.generate.call_count, models)
        self.assertEqual(self.handler.call_count, tools)
        final_events = [event for event in self.events if isinstance(event, RunFinishedEvent)]
        self.assertEqual(len(final_events), 1)
        self.assertIs(self.events[-1], final_events[0])
        self.assertEqual((final_events[0].model_calls, final_events[0].tool_calls), (models, tools))
        self.assertEqual(final_events[0].termination_reason, "cancelled")
        self.assertTrue(all(event.run_id == final_events[0].run_id for event in self.events))
        self.assertEqual(sum(event.kind == "tool_started" for event in self.events), tools)
        self.assertEqual(sum(event.kind == "tool_finished" for event in self.events), tools)
        tool_messages = [message for message in result.messages if message["role"] == "tool"]
        cancelled = [message for message in tool_messages
                     if json.loads(message["content"]).get("error", {}).get("code") == "cancelled"]
        self.assertEqual([message["tool_call_id"] for message in cancelled], skipped)

    def test_cancelled_before_start_makes_no_request_or_request_event(self) -> None:
        self.cancel.set()
        self.model.generate.return_value = completion()
        result = self.execute()
        self.assert_cancelled(result, models=0, tools=0, skipped=[])
        self.assertEqual([event.kind for event in self.events], ["run_finished"])

    def test_each_run_passes_its_token_without_mutating_original_context(self) -> None:
        for token in [self.cancel, Event(), None]:
            with self.subTest(token=token):
                self.model.generate.side_effect = [completion("a"), completion()]
                self.handler.reset_mock()
                result = run_agent(
                    user_input="Observe.", system_prompt="Use tools when needed.",
                    model=self.model, context=self.context, tool_registry=self.registry,
                    limits=RunLimits(), cancel_event=token,
                )
                self.assertEqual(result.termination_reason, "completed")
                execution_context = self.handler.call_args.args[0]
                self.assertIsNot(execution_context, self.context)
                self.assertEqual(execution_context.workspace, self.context.workspace)
                self.assertIs(execution_context.cancel_event, token)
                self.assertIsNone(self.context.cancel_event)

    def test_cancel_during_model_call_records_response_and_rejects_whole_batch(self) -> None:
        def generate(messages, *, tools):
            self.cancel.set()
            return completion("a", "b")
        self.model.generate.side_effect = generate
        result = self.execute()
        self.assert_cancelled(result, models=1, tools=0, skipped=["a", "b"])
        self.assertEqual([message["role"] for message in result.messages],
                         ["system", "user", "assistant", "tool", "tool"])

    def test_cancel_during_final_response_returns_cancelled_instead_of_answer(self) -> None:
        def generate(messages, *, tools):
            self.cancel.set()
            return completion()
        self.model.generate.side_effect = generate
        result = self.execute()
        self.assert_cancelled(result, models=1, tools=0, skipped=[])
        self.assertEqual(result.messages[-1]["content"], "Done")

    def test_cancel_after_first_tool_keeps_observation_and_skips_remaining_calls(self) -> None:
        for failure in [False, True]:
            with self.subTest(failure=failure):
                self.cancel.clear()
                self.events.clear()
                self.model.reset_mock()
                self.handler.reset_mock()
                self.handler.side_effect = ValueError("Expected failure") if failure else None
                self.model.generate.return_value = completion("a", "b", "c")

                def observe(event):
                    self.events.append(event)
                    if isinstance(event, ToolFinishedEvent):
                        self.cancel.set()

                result = self.execute(on_event=observe)
                self.assert_cancelled(result, models=1, tools=1, skipped=["b", "c"])
                observations = [message for message in result.messages if message["role"] == "tool"]
                self.assertEqual([message["tool_call_id"] for message in observations], ["a", "b", "c"])
                self.assertEqual(json.loads(observations[0]["content"])["success"], not failure)

    def test_cancel_after_last_tool_wins_over_last_step_exhaustion(self) -> None:
        self.model.generate.return_value = completion("a")
        def observe(event):
            self.events.append(event)
            if isinstance(event, ToolFinishedEvent):
                self.cancel.set()
        result = self.execute(steps=1, on_event=observe)
        self.assert_cancelled(result, models=1, tools=1, skipped=[])
        self.assertTrue(json.loads(result.messages[-1]["content"])["success"])

    def test_request_callback_cancellation_prevents_model_dispatch(self) -> None:
        self.model.generate.return_value = completion()
        def observe(event):
            self.events.append(event)
            if event.kind == "model_request":
                self.cancel.set()
        result = self.execute(on_event=observe)
        self.assert_cancelled(result, models=0, tools=0, skipped=[])

    def test_incomplete_response_policy_precedes_response_cancellation(self) -> None:
        def generate(messages, *, tools):
            self.cancel.set()
            return completion("a", finish_reason="length")
        self.model.generate.side_effect = generate
        result = self.execute()
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertEqual((result.model_calls, result.tool_calls), (1, 0))
        self.assertFalse(any(message["role"] == "tool" for message in result.messages))

    def test_unset_or_absent_token_preserves_normal_completion(self) -> None:
        for token in [True, False]:
            with self.subTest(token=token):
                self.events.clear()
                self.model.reset_mock()
                self.model.generate.return_value = completion()
                result = self.execute(token=token)
                self.assertEqual(result.termination_reason, "completed")
                self.assertEqual(result.answer, "Done")
                self.model.generate.assert_called_once()

    def test_cancel_helper_appends_feedback_and_preserves_existing_counts(self) -> None:
        messages = [{"role": "user", "content": "Task"}]
        state = RunState(messages=messages, model_calls=2, tool_calls=1,
                         run_id="run_1", on_event=self.events.append)
        result = state.cancel(["b", "c"])
        self.assertIs(result.messages, messages)
        self.assertEqual((result.model_calls, result.tool_calls), (2, 1))
        self.assertEqual([message["tool_call_id"] for message in messages[1:]], ["b", "c"])
        self.assertEqual(self.events, [RunFinishedEvent(
            run_id="run_1", model_calls=2, tool_calls=1, termination_reason="cancelled", usage=state.usage,
        )])
