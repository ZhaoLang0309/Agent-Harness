import io
import json
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.model_call import model_response_event
from agent_harness.cli import print_event
from agent_harness.config import RunLimits
from agent_harness.event import ModelResponseEvent
from agent_harness.tool_registry import ToolContext, ToolRegistry


def completion(*, usage=None, finish_reason="stop", tools=False):
    message = {"role": "assistant", "content": "Done"}
    if tools:
        message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_a", "type": "function", "function": {
                "name": "unused", "arguments": "{}",
            }},
        ]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        usage=usage, choices=[{"index": 0, "finish_reason": finish_reason,
                               "message": message}],
    )


class ModelResponseEventTests(unittest.TestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())))
        self.model = Mock()
        self.events = []
        self.cancel = Event()

    def execute(self, observer=None):
        return run_agent(
            user_input="Observe.", system_prompt="Use tools when needed.",
            model=self.model, context=self.context, tool_registry=ToolRegistry(),
            limits=RunLimits(), cancel_event=self.cancel,
            on_event=observer or self.events.append,
        )

    def test_usage_mapping_preserves_missing_zero_and_reported_values(self):
        for usage, expected in [
            (None, (None, None, None)),
            ({"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, (0, 0, 0)),
            ({"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}, (7, 3, 10)),
        ]:
            with self.subTest(usage=usage):
                response = completion(usage=usage)
                before = response.model_dump()
                event = model_response_event(
                    response, run_id="run_a", step=2, elapsed_seconds=0.25, attempt=1,
                )
                self.assertEqual((event.prompt_tokens, event.completion_tokens, event.total_tokens), expected)
                self.assertEqual((event.run_id, event.step, event.elapsed_seconds), ("run_a", 2, 0.25))
                self.assertEqual(response.model_dump(), before)

    def test_timing_excludes_request_callback_and_response_callback(self):
        timeline = []

        def observe(event):
            self.events.append(event)
            if event.kind == "model_request":
                self.assertEqual(timeline, [])
                timeline.append("request callback")
            elif event.kind == "model_response":
                self.assertEqual(timeline, ["request callback", "start", "generate", "end"])

        def clock():
            label, value = next(ticks)
            timeline.append(label)
            return value

        def generate(**kwargs):
            timeline.append("generate")
            return completion()

        ticks = iter([("start", 10), ("end", 10.25)])
        self.model.generate.side_effect = generate
        with patch("agent_harness.model_call.time.perf_counter", side_effect=clock):
            result = self.execute(observe)
        self.assertEqual(result.model_calls, 1)
        response = self.events[1]
        self.assertEqual(response.elapsed_seconds, 0.25)
        self.assertEqual([event.kind for event in self.events],
                         ["model_request", "model_response", "run_finished"])
        self.assertEqual(self.events[0].step, response.step)
        self.assertEqual(self.events[0].run_id, response.run_id)

    def test_each_response_reports_its_own_usage_and_step(self):
        self.model.generate.side_effect = [
            completion(tools=True, finish_reason="tool_calls", usage={
                "prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10,
            }),
            completion(usage={"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14}),
        ]
        result = self.execute()
        responses = [event for event in self.events if isinstance(event, ModelResponseEvent)]
        self.assertEqual([event.step for event in responses], [1, 2])
        self.assertEqual([event.total_tokens for event in responses], [10, 14])
        self.assertEqual(result.model_calls, len(responses))

    def test_request_callback_cancellation_emits_no_response_or_timing(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "model_request":
                self.cancel.set()

        with patch("agent_harness.model_call.time.perf_counter") as clock:
            result = self.execute(observe)
        self.assertEqual(result.model_calls, 0)
        self.assertFalse(any(isinstance(event, ModelResponseEvent) for event in self.events))
        self.model.generate.assert_not_called()
        clock.assert_not_called()

    def test_model_exception_emits_no_response(self):
        self.model.generate.side_effect = RuntimeError("Provider unavailable")
        with self.assertRaisesRegex(RuntimeError, "Provider unavailable"):
            self.execute()
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])

    def test_response_callback_cancellation_preserves_response_and_skips_tools(self):
        for tools in [False, True]:
            with self.subTest(tools=tools):
                self.cancel.clear()
                self.events.clear()
                self.model.generate.return_value = completion(
                    tools=tools, finish_reason="tool_calls" if tools else "stop",
                )

                def observe(event):
                    self.events.append(event)
                    if event.kind == "model_response":
                        self.cancel.set()

                result = self.execute(observe)
                self.assertEqual(result.termination_reason, "cancelled")
                self.assertEqual((result.model_calls, result.tool_calls), (1, 0))
                self.assertEqual(result.messages[2]["role"], "assistant")
                if tools:
                    self.assertEqual(json.loads(result.messages[-1]["content"])["error"]["code"], "cancelled")
                self.assertEqual([event.kind for event in self.events],
                                 ["model_request", "model_response", "run_finished"])

    def test_incomplete_response_priority_survives_response_callback_cancellation(self):
        self.model.generate.return_value = completion(finish_reason="length")

        def observe(event):
            self.events.append(event)
            if event.kind == "model_response":
                self.cancel.set()

        result = self.execute(observe)
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertEqual(sum(isinstance(event, ModelResponseEvent) for event in self.events), 1)

    def test_cli_serializes_missing_usage_as_null(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            print_event(model_response_event(completion(), run_id="run_a", step=1, elapsed_seconds=0.25, attempt=1))
        payload = json.loads(stderr.getvalue())
        self.assertEqual(payload["kind"], "model_response")
        self.assertIsNone(payload["total_tokens"])
        self.assertEqual(payload["elapsed_seconds"], 0.25)
