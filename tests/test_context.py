import json
import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion
from pydantic import ValidationError

from agent_harness.agent_loop import run_agent
from agent_harness.config import RunLimits
from agent_harness.context import (
    ContextEstimate,
    JsonHeuristicEstimator,
    estimate_context,
    is_context_over_limit,
)
from agent_harness.context_serialization import serialized_request_size
from agent_harness.event import ContextEstimatedEvent
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.trace import JsonlTraceWriter, serialize_agent_event
from agent_harness.validation import FrozenModel


def estimate(tokens):
    return ContextEstimate(estimated_input_tokens=tokens, method="fake-v1")


class ContextContractTests(unittest.TestCase):
    def test_snapshot_reuses_frozen_policy_and_accepts_zero(self):
        snapshot = estimate(0)
        self.assertIsInstance(snapshot, FrozenModel)
        with self.assertRaises(ValidationError):
            snapshot.method = "other"

    def test_snapshot_rejects_invalid_counts(self):
        for value in [-1, True, False, 1.5, "1", None]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                estimate(value)

    def test_snapshot_requires_both_fields_and_forbids_extras(self):
        for fields in [{}, {"estimated_input_tokens": 1}, {"method": "fake"},
                       {"estimated_input_tokens": 1, "method": "fake", "extra": 1},
                       {"estimated_input_tokens": 1, "method": " \n"}]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                ContextEstimate(**fields)

    def test_limits_use_strict_positive_integer_and_allow_none(self):
        self.assertIsNone(RunLimits().max_input_tokens)
        self.assertEqual(RunLimits(max_input_tokens=1).max_input_tokens, 1)
        for value in [0, -1, True, False, "1", 1.0]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                RunLimits(max_input_tokens=value)

    def test_exact_budget_boundary_is_inclusive(self):
        for tokens, maximum, exceeded in [(100, None, False), (0, 1, False),
                                           (99, 100, False), (100, 100, False), (101, 100, True)]:
            with self.subTest(tokens=tokens, maximum=maximum):
                self.assertEqual(is_context_over_limit(estimate=estimate(tokens), max_input_tokens=maximum), exceeded)

    def test_serialization_counts_utf8_bytes_and_full_tool_declaration(self):
        messages = [{"role": "user", "content": "中文"}]
        expected = '{"messages":[{"content":"中文","role":"user"}],"tools":[]}'
        self.assertEqual(serialized_request_size(messages=messages, tools=[]), len(expected.encode("utf-8")))
        self.assertGreater(len(expected.encode("utf-8")), len(expected))
        self.assertGreater(serialized_request_size(messages=messages, tools=[{"type": "function"}]),
                           serialized_request_size(messages=messages, tools=[]))

    def test_serialization_is_deterministic_without_mutating_input(self):
        first = [{"role": "user", "content": " x "}]
        second = [{"content": " x ", "role": "user"}]
        snapshot = deepcopy(first)
        self.assertEqual(serialized_request_size(messages=first, tools=[]),
                         serialized_request_size(messages=second, tools=[]))
        self.assertEqual(first, snapshot)

    def test_serialization_rejects_nonfinite_and_nonserializable_values(self):
        for value, error_type in [(float("nan"), ValueError), (object(), TypeError)]:
            with self.subTest(value=value), self.assertRaises(error_type):
                serialized_request_size(messages=[{"role": "user", "content": value}], tools=[])

    def test_heuristic_rounds_up_and_identifies_method(self):
        for size, tokens in [(0, 0), (1, 1), (4, 1), (5, 2), (8, 2)]:
            with self.subTest(size=size), patch("agent_harness.context.serialized_request_size", return_value=size):
                result = JsonHeuristicEstimator().estimate(messages=[], tools=[])
            self.assertEqual(result, ContextEstimate(estimated_input_tokens=tokens, method="json-utf8-div4-v1"))

    def test_estimator_receives_independent_nested_snapshots(self):
        messages = [{"role": "assistant", "tool_calls": [{"function": {"arguments": "{}"}}]}]
        tools = [{"type": "function", "function": {"parameters": {"properties": {"x": {"type": "string"}}}}}]
        original = deepcopy((messages, tools))
        def mutate(*, messages, tools):
            messages[0]["tool_calls"][0]["function"]["arguments"] = "changed"
            tools[0]["function"]["parameters"]["properties"]["x"]["type"] = "changed"
            return estimate(1)
        estimator = Mock()
        estimator.estimate.side_effect = mutate
        self.assertEqual(estimate_context(estimator=estimator, messages=messages, tools=tools), estimate(1))
        self.assertEqual((messages, tools), original)

    def test_invalid_return_is_not_coerced(self):
        for value in [None, 1, {}, {"estimated_input_tokens": 1, "method": "fake"}]:
            estimator = Mock()
            estimator.estimate.return_value = value
            with self.subTest(value=value), self.assertRaisesRegex(TypeError, "Context estimator must return ContextEstimate."):
                estimate_context(estimator=estimator, messages=[], tools=[])

    def test_estimator_exception_identity_is_preserved(self):
        error = ValueError("estimation failed")
        estimator = Mock()
        estimator.estimate.side_effect = error
        with self.assertRaises(ValueError) as caught:
            estimate_context(estimator=estimator, messages=[], tools=[])
        self.assertIs(caught.exception, error)

    def test_event_is_frozen_and_serializes_measurement_only(self):
        event = ContextEstimatedEvent(run_id="run", step=1, estimated_input_tokens=10,
                                      method="fake-v1", max_input_tokens=None)
        with self.assertRaises(FrozenInstanceError):
            event.step = 2
        self.assertEqual(json.loads(serialize_agent_event(event)), {
            "kind": "context_estimated", "run_id": "run", "step": 1,
            "estimated_input_tokens": 10, "method": "fake-v1", "max_input_tokens": None,
        })


class RecordArguments(ToolArguments):
    value: str = "default"


def response(*, tool=False, usage=None):
    message = ({"role": "assistant", "tool_calls": [{
        "id": "call_record", "type": "function", "function": {"name": "record", "arguments": "{}"},
    }]} if tool else {"role": "assistant", "content": "Done"})
    return ChatCompletion(id="fake", object="chat.completion", created=0, model="fake", usage=usage,
                          choices=[{"index": 0, "finish_reason": "tool_calls" if tool else "stop", "message": message}])


class ContextRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.workspace)
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"content": "large tool result"})
        self.registry.register(name="record", description="Record action.", arguments_model=RecordArguments)(self.handler)
        self.model = Mock()
        self.model.generate.return_value = response()
        self.events = []
        self.cancel = Event()
        self.estimator = Mock()
        self.estimator.estimate.return_value = estimate(10)

    def run_agent(self, *, limits=None, estimator=None, previous_run=None, on_event=None):
        return run_agent(user_input="Task", system_prompt="System", model=self.model,
                         context=self.context, tool_registry=self.registry,
                         limits=limits if limits is not None else RunLimits(),
                         context_estimator=estimator, previous_run=previous_run,
                         on_event=on_event if on_event is not None else self.events.append,
                         cancel_event=self.cancel)

    def test_default_behavior_does_not_call_estimation(self):
        with patch("agent_harness.context_preparation.estimate_context") as measure:
            result = self.run_agent()
        measure.assert_not_called()
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual([event.kind for event in self.events], ["model_request", "model_response", "run_finished"])

    def test_observation_mode_emits_before_request_with_matching_step(self):
        result = self.run_agent(estimator=self.estimator)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual([event.kind for event in self.events],
                         ["context_estimated", "model_request", "model_response", "run_finished"])
        measured, requested = self.events[:2]
        self.assertEqual(measured.step, requested.step)
        self.assertEqual(measured.step, 1)
        self.assertIsNone(measured.max_input_tokens)
        self.assertEqual(measured.run_id, requested.run_id)

    def test_exact_limit_allows_request(self):
        result = self.run_agent(limits=RunLimits(max_input_tokens=10), estimator=self.estimator)
        self.assertEqual(result.termination_reason, "completed")
        self.model.generate.assert_called_once()

    def test_initial_overflow_finishes_without_request_or_permission(self):
        result = self.run_agent(limits=RunLimits(max_input_tokens=9), estimator=self.estimator)
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        self.assertIsNone(result.answer)
        self.assertEqual((result.model_calls, result.tool_calls), (0, 0))
        self.model.generate.assert_not_called()
        self.handler.assert_not_called()
        self.assertEqual([event.kind for event in self.events], ["context_estimated", "run_finished"])

    def test_budget_without_injected_estimator_uses_baseline(self):
        result = self.run_agent(limits=RunLimits(max_input_tokens=1))
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        self.assertEqual(self.events[0].method, "json-utf8-div4-v1")
        self.model.generate.assert_not_called()

    def test_falsey_estimator_is_not_replaced(self):
        class FalseyEstimator:
            def __bool__(self):
                return False
            def estimate(self, **kwargs):
                return estimate(0)
        result = self.run_agent(limits=RunLimits(max_input_tokens=1), estimator=FalseyEstimator())
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(self.events[0].method, "fake-v1")

    def test_tool_result_is_reestimated_before_next_request(self):
        self.model.generate.side_effect = [response(tool=True), response()]
        self.estimator.estimate.side_effect = [estimate(5), estimate(11)]
        result = self.run_agent(limits=RunLimits(max_input_tokens=10), estimator=self.estimator)
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        self.assertEqual((result.model_calls, result.tool_calls), (1, 1))
        self.model.generate.assert_called_once()
        self.handler.assert_called_once()
        self.assertEqual(result.messages[-1]["role"], "tool")
        self.assertTrue(json.loads(result.messages[-1]["content"])["success"])
        self.assertEqual(self.estimator.estimate.call_args.kwargs["messages"], result.messages)
        self.assertEqual([event.step for event in self.events if event.kind == "context_estimated"], [1, 2])

    def test_observation_mode_reestimates_each_step(self):
        self.model.generate.side_effect = [response(tool=True), response()]
        self.run_agent(estimator=self.estimator)
        self.assertEqual(self.estimator.estimate.call_count, 2)
        self.assertEqual(self.estimator.estimate.call_args.kwargs["messages"][-1]["role"], "tool")
        self.assertEqual(self.estimator.estimate.call_args.kwargs["tools"], self.registry.api_tools())

    def test_final_allowed_step_does_not_measure_unused_next_request(self):
        self.model.generate.return_value = response(tool=True)
        result = self.run_agent(limits=RunLimits(max_steps=1), estimator=self.estimator)
        self.assertEqual(result.termination_reason, "max_steps_exceeded")
        self.estimator.estimate.assert_called_once()
        self.handler.assert_called_once()

    def test_model_retries_share_one_estimate_and_preserve_actual_usage(self):
        self.model.generate.side_effect = [ModelError("Timeout", category="timeout", retryable=True),
                                           response(usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5})]
        result = self.run_agent(limits=RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=0)),
                                estimator=self.estimator)
        self.estimator.estimate.assert_called_once()
        self.assertEqual(self.model.generate.call_count, 2)
        self.assertEqual(len([event for event in self.events if event.kind == "context_estimated"]), 1)
        self.assertEqual((result.usage.prompt_tokens, result.usage.completion_tokens, result.usage.total_tokens), (3, 2, 5))
        self.assertEqual([event.attempt for event in self.events if event.kind == "model_request"], [1, 2])

    def test_missing_provider_usage_is_not_filled_from_estimate(self):
        result = self.run_agent(estimator=self.estimator)
        self.assertEqual((result.usage.prompt_tokens, result.usage.reported_calls, result.usage.missing_calls), (0, 0, 1))

    def test_pre_cancel_skips_estimation(self):
        self.cancel.set()
        result = self.run_agent(estimator=self.estimator)
        self.assertEqual(result.termination_reason, "cancelled")
        self.estimator.estimate.assert_not_called()
        self.model.generate.assert_not_called()
        self.assertEqual([event.kind for event in self.events], ["run_finished"])

    def test_cancellation_during_estimation_skips_estimate_event(self):
        def cancelled(**kwargs):
            self.cancel.set()
            return estimate(100)
        self.estimator.estimate.side_effect = cancelled
        result = self.run_agent(limits=RunLimits(max_input_tokens=1), estimator=self.estimator)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual([event.kind for event in self.events], ["run_finished"])
        self.model.generate.assert_not_called()

    def test_callback_cancellation_takes_precedence_over_overflow(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "context_estimated":
                self.cancel.set()
        result = self.run_agent(limits=RunLimits(max_input_tokens=1), estimator=self.estimator, on_event=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual([event.kind for event in self.events], ["context_estimated", "run_finished"])
        self.model.generate.assert_not_called()

    def test_estimator_error_propagates_without_model_events_or_retry(self):
        original = ValueError("estimator failed")
        self.estimator.estimate.side_effect = original
        with self.assertRaises(ValueError) as caught:
            self.run_agent(estimator=self.estimator)
        self.assertIs(caught.exception, original)
        self.assertEqual(self.events, [])
        self.model.generate.assert_not_called()

    def test_invalid_return_propagates_even_when_estimator_requests_cancel(self):
        def invalid(**kwargs):
            self.cancel.set()
            return {}
        self.estimator.estimate.side_effect = invalid
        with self.assertRaises(TypeError):
            self.run_agent(estimator=self.estimator)
        self.assertEqual(self.events, [])
        self.model.generate.assert_not_called()

    def test_estimate_callback_error_is_not_model_failure(self):
        original = OSError("trace failed")
        def observe(event):
            self.events.append(event)
            raise original
        with self.assertRaises(OSError) as caught:
            self.run_agent(estimator=self.estimator, on_event=observe)
        self.assertIs(caught.exception, original)
        self.assertEqual([event.kind for event in self.events], ["context_estimated"])
        self.model.generate.assert_not_called()

    def previous_run(self):
        return AgentRun("Earlier answer", "completed", 1, [
            {"role": "system", "content": "System"}, {"role": "user", "content": "Earlier task"},
            {"role": "assistant", "content": "Earlier answer"},
        ])

    def test_estimation_sees_trimmed_history_and_selected_tools(self):
        previous = self.previous_run()
        snapshot = deepcopy(previous)
        self.registry = self.registry.select([])
        self.run_agent(limits=RunLimits(max_history_turns=1), estimator=self.estimator, previous_run=previous)
        self.assertEqual(self.estimator.estimate.call_args.kwargs, {
            "messages": [{"role": "system", "content": "System"}, {"role": "user", "content": "Task"}],
            "tools": [],
        })
        self.assertEqual(previous, snapshot)

    def test_overflow_does_not_change_completed_session_and_cannot_be_saved(self):
        path = self.workspace / "session.json"
        previous = self.previous_run()
        save_session(path=path, run=previous)
        original = path.read_bytes()
        result = self.run_agent(limits=RunLimits(max_input_tokens=1), estimator=self.estimator, previous_run=previous)
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        self.assertEqual(load_session(path=path), previous)
        with self.assertRaises(ValueError):
            save_session(path=path, run=result)
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaises(ValueError):
            self.run_agent(previous_run=result)

    def test_jsonl_keeps_context_measurement_separate_from_usage(self):
        path = self.workspace / "trace.jsonl"
        writer = JsonlTraceWriter(path)
        try:
            self.run_agent(estimator=self.estimator, on_event=writer)
        finally:
            writer.close()
        events = [json.loads(line) for line in path.read_text().splitlines()]
        self.assertEqual(events[0]["kind"], "context_estimated")
        self.assertEqual(events[0]["step"], 1)
        self.assertIsNone(events[0]["max_input_tokens"])
        self.assertIsNone(events[2]["prompt_tokens"])
        self.assertEqual(events[-1]["usage"]["missing_calls"], 1)


if __name__ == "__main__":
    unittest.main()
