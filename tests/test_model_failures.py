import json
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.config import RunLimits
from agent_harness.event import ModelFailedEvent
from agent_harness.providers.base import ModelError
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event


def completion(*, tools=False, finish_reason=None):
    message = {"role": "assistant", "content": "Done"}
    if tools:
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_record", "type": "function", "function": {
                "name": "record", "arguments": "{}",
            },
        }]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": finish_reason or ("tool_calls" if tools else "stop"),
                  "message": message}],
    )


class ModelFailureTests(unittest.TestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())))
        self.model = Mock()
        self.events = []
        self.cancel = Event()
        self.registry = ToolRegistry()
        self.error = ModelError("Model request was rate limited.",
                                category="rate_limit", retryable=True, status_code=429)

    def execute(self, *, observer=None, previous=None):
        return run_agent(
            user_input="Observe.", system_prompt="Use tools.", model=self.model,
            context=self.context, tool_registry=self.registry, limits=RunLimits(),
            cancel_event=self.cancel, previous_run=previous, on_event=observer,
        )

    def test_classified_failure_is_correlated_timed_and_rethrown_without_retry(self):
        timeline = []
        def observe(event):
            self.events.append(event)
            timeline.append(event.kind)
        def generate(**kwargs):
            timeline.append("generate")
            raise self.error
        def clock():
            timeline.append("clock")
            return next(ticks)
        ticks = iter([10.0, 10.25])
        self.model.generate.side_effect = generate
        with patch("agent_harness.agent_loop.time.perf_counter", side_effect=clock):
            with self.assertRaises(ModelError) as caught:
                self.execute(observer=observe)
        self.assertIs(caught.exception, self.error)
        self.model.generate.assert_called_once()
        self.assertEqual(timeline, ["model_request", "clock", "generate", "clock", "model_failed"])
        request, failed = self.events
        self.assertEqual((failed.run_id, failed.step), (request.run_id, request.step))
        self.assertEqual((failed.step, failed.elapsed_seconds, failed.category,
                          failed.retryable, failed.status_code, failed.message),
                         (1, 0.25, "rate_limit", True, 429, str(self.error)))

    def test_unknown_failure_uses_safe_message_and_same_exception(self):
        source = RuntimeError("PRIVATE")
        self.model.generate.side_effect = source
        with self.assertRaises(RuntimeError) as caught:
            self.execute(observer=self.events.append)
        self.assertIs(caught.exception, source)
        failed = self.events[-1]
        self.assertEqual((failed.category, failed.retryable, failed.status_code, failed.message),
                         ("unknown", False, None, "Model request failed unexpectedly."))
        self.assertNotIn("PRIVATE", serialize_agent_event(failed))

    def test_failure_does_not_duplicate_runtime_frame_in_traceback(self):
        self.model.generate.side_effect = self.error
        try:
            self.execute()
        except ModelError as error:
            names = []
            traceback = error.__traceback__
            while traceback is not None:
                names.append(traceback.tb_frame.f_code.co_name)
                traceback = traceback.tb_next
            self.assertEqual(names.count("run_agent"), 1)
        else:
            self.fail("Expected a model failure")

    def test_failure_after_tool_execution_keeps_history_and_does_not_repeat_tool(self):
        handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record once.", arguments_model=ToolArguments)(handler)
        requests = []
        histories = []
        def generate(messages, **kwargs):
            requests.append(deepcopy(messages))
            histories.append(messages)
            if len(requests) == 1:
                return completion(tools=True)
            raise self.error
        self.model.generate.side_effect = generate
        with self.assertRaises(ModelError):
            self.execute(observer=self.events.append)
        handler.assert_called_once()
        self.assertEqual(self.model.generate.call_count, 2)
        self.assertEqual([event.kind for event in self.events], [
            "model_request", "model_response", "tool_started", "tool_finished",
            "model_request", "model_failed",
        ])
        self.assertEqual(self.events[-1].step, 2)
        self.assertEqual([message["role"] for message in requests[-1]],
                         ["system", "user", "assistant", "tool"])
        self.assertEqual(histories[-1], requests[-1])

    def test_previous_completed_run_is_unchanged(self):
        self.model.generate.return_value = completion()
        previous = self.execute()
        snapshot = deepcopy(previous)
        self.model.generate.side_effect = self.error
        with self.assertRaises(ModelError):
            self.execute(previous=previous, observer=self.events.append)
        self.assertEqual(previous, snapshot)

    def test_failure_without_observer_still_propagates(self):
        self.model.generate.side_effect = self.error
        with self.assertRaises(ModelError) as caught:
            self.execute()
        self.assertIs(caught.exception, self.error)
        self.model.generate.assert_called_once()

    def test_request_callback_cancellation_prevents_failure_and_model_call(self):
        def observe(event):
            self.events.append(event)
            self.cancel.set()
        self.model.generate.side_effect = self.error
        result = self.execute(observer=observe)
        self.assertEqual(result.model_calls, 0)
        self.assertEqual(result.usage.reported_calls + result.usage.missing_calls, 0)
        self.assertEqual([event.kind for event in self.events], ["model_request", "run_finished"])
        self.model.generate.assert_not_called()

    def test_failure_callback_cancellation_does_not_replace_model_error(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "model_failed":
                self.cancel.set()
        self.model.generate.side_effect = self.error
        with self.assertRaises(ModelError) as caught:
            self.execute(observer=observe)
        self.assertIs(caught.exception, self.error)
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])

    def test_callback_errors_are_not_reported_as_model_failures(self):
        for kind in ["model_request", "model_response", "model_failed"]:
            with self.subTest(kind=kind):
                events = []
                source = OSError("Trace write failed")
                self.model.generate.side_effect = self.error if kind == "model_failed" else None
                self.model.generate.return_value = completion()
                def observe(event):
                    events.append(event)
                    if event.kind == kind:
                        raise source
                with self.assertRaises(OSError) as caught:
                    self.execute(observer=observe)
                self.assertIs(caught.exception, source)
                self.assertEqual(events[-1].kind, kind)
                self.assertEqual(sum(event.kind == "model_failed" for event in events),
                                 int(kind == "model_failed"))

    def test_keyboard_interrupt_is_not_a_model_failure(self):
        self.model.generate.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.execute(observer=self.events.append)
        self.assertEqual([event.kind for event in self.events], ["model_request"])

    def test_incomplete_response_is_not_a_model_failure(self):
        self.model.generate.return_value = completion(finish_reason="length")
        result = self.execute(observer=self.events.append)
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertEqual([event.kind for event in self.events],
                         ["model_request", "model_response", "run_finished"])

    def test_failed_event_is_immutable_and_serializes_null_status(self):
        event = ModelFailedEvent("run", 1, 0.25, "timeout", True, "Model request timed out.")
        with self.assertRaises(FrozenInstanceError):
            event.step = 2
        self.assertEqual(json.loads(serialize_agent_event(event)), {
            "kind": "model_failed", "run_id": "run", "step": 1,
            "elapsed_seconds": 0.25, "category": "timeout", "retryable": True,
            "message": "Model request timed out.", "status_code": None, "attempt": 1,
        })

