import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.model_call import generate_with_retries
from agent_harness.config import RunLimits
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


def response(*, tools=False, finish_reason=None):
    message = {"role": "assistant", "content": "Done"}
    if tools:
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_once", "type": "function", "function": {"name": "record", "arguments": "{}"},
        }]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        usage={"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
        choices=[{"index": 0, "finish_reason": finish_reason or ("tool_calls" if tools else "stop"),
                  "message": message}],
    )


def temporary_error():
    return ModelError("Model request timed out.", category="timeout", retryable=True)


class GenerateRetryTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        self.model.generate.return_value = response()
        self.events = []
        self.cancel = Event()
        self.wait = self.enterContext(patch("agent_harness.model_call.wait_for_retry", return_value=True))

    def execute(self, *, retries=2, observer=None):
        return generate_with_retries(
            model=self.model, messages=[{"role": "user", "content": "Observe."}], tools=[],
            run_id="run", step=1, retry_policy=RetryPolicy(max_retries=retries),
            on_event=self.events.append if observer is None else observer, cancel_event=self.cancel,
        )

    def test_zero_retries_still_sends_initial_request(self):
        result = self.execute(retries=0)
        self.assertIsNotNone(result)
        self.assertEqual(result[2], 1)
        self.model.generate.assert_called_once()
        self.wait.assert_not_called()

    def test_zero_retries_propagates_temporary_failure(self):
        error = temporary_error()
        self.model.generate.side_effect = error
        with self.assertRaises(ModelError) as caught:
            self.execute(retries=0)
        self.assertIs(caught.exception, error)
        self.model.generate.assert_called_once()
        self.wait.assert_not_called()

    def test_two_failures_then_success_preserve_attempt_and_delay(self):
        final = response()
        self.model.generate.side_effect = [temporary_error(), temporary_error(), final]
        result = self.execute()
        self.assertIs(result[0], final)
        self.assertEqual(result[2], 3)
        self.assertEqual([(event.kind, event.step, event.attempt) for event in self.events], [
            ("model_request", 1, 1), ("model_failed", 1, 1), ("model_retry", 1, 1),
            ("model_request", 1, 2), ("model_failed", 1, 2), ("model_retry", 1, 2),
            ("model_request", 1, 3),
        ])
        self.assertEqual([event.delay_seconds for event in self.events if event.kind == "model_retry"], [0.5, 1])
        self.assertEqual(self.model.generate.call_count, 3)

    def test_exhaustion_raises_last_exception_without_fourth_request(self):
        failures = [temporary_error() for _ in range(3)]
        self.model.generate.side_effect = failures
        with self.assertRaises(ModelError) as caught:
            self.execute()
        self.assertIs(caught.exception, failures[-1])
        self.assertEqual(self.model.generate.call_count, 3)
        self.assertEqual(self.wait.call_count, 2)

    def test_terminal_errors_do_not_retry_even_when_cancellation_is_requested(self):
        for error in [ModelError("Denied", category="authentication_error", retryable=False), RuntimeError("bug")]:
            with self.subTest(error=error):
                self.cancel.clear()
                self.events.clear()
                self.model.generate.reset_mock()
                self.model.generate.side_effect = error
                def observe(event):
                    self.events.append(event)
                    if event.kind == "model_failed":
                        self.cancel.set()
                with self.assertRaises(type(error)) as caught:
                    self.execute(observer=observe)
                self.assertIs(caught.exception, error)
                self.model.generate.assert_called_once()
                self.assertEqual([event.kind for event in self.events], ["model_request", "model_failed"])
        self.wait.assert_not_called()

    def test_recoverable_failure_callback_can_cancel_before_wait(self):
        self.model.generate.side_effect = temporary_error()
        def observe(event):
            self.events.append(event)
            if event.kind == "model_failed":
                self.cancel.set()
        self.assertIsNone(self.execute(observer=observe))
        self.model.generate.assert_called_once()
        self.wait.assert_not_called()

    def test_cancellation_during_wait_returns_none(self):
        self.model.generate.side_effect = temporary_error()
        self.wait.return_value = False
        self.assertIsNone(self.execute())
        self.model.generate.assert_called_once()

    def test_retry_callback_cancellation_does_not_send_next_request(self):
        self.model.generate.side_effect = temporary_error()
        def observe(event):
            self.events.append(event)
            if event.kind == "model_retry":
                self.cancel.set()
        self.wait.side_effect = lambda **kwargs: not self.cancel.is_set()
        self.assertIsNone(self.execute(observer=observe))
        self.model.generate.assert_called_once()

    def test_retry_observer_and_wait_failures_are_not_retried(self):
        error = OSError("Trace storage failed")
        self.model.generate.side_effect = temporary_error()
        def observe(event):
            self.events.append(event)
            if event.kind == "model_retry":
                raise error
        with self.assertRaises(OSError) as caught:
            self.execute(observer=observe)
        self.assertIs(caught.exception, error)
        self.model.generate.assert_called_once()
        self.wait.assert_not_called()
        self.wait.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.execute()

    def test_timing_covers_only_successful_generate(self):
        self.model.generate.side_effect = [temporary_error(), response()]
        with patch("agent_harness.model_call.time.perf_counter", side_effect=[10, 11, 20, 20.25]):
            result = self.execute()
        self.assertEqual(result[1], 0.25)
        self.assertEqual(self.events[1].elapsed_seconds, 1)

    def test_elapsed_time_failure_is_not_reported_as_generate_failure(self):
        error = RuntimeError("Clock failed")
        with patch("agent_harness.model_call.time.perf_counter", side_effect=[10, error, 11]):
            with self.assertRaises(RuntimeError) as caught:
                self.execute()
        self.assertIs(caught.exception, error)
        self.assertEqual([event.kind for event in self.events], ["model_request"])


class RuntimeRetryTests(unittest.TestCase):
    def setUp(self):
        self.context = ToolContext(Path(self.enterContext(TemporaryDirectory())))
        self.model = Mock()
        self.events = []
        self.cancel = Event()
        self.registry = ToolRegistry()
        self.wait = self.enterContext(patch("agent_harness.model_call.wait_for_retry", return_value=True))

    def execute(self, *, retries=2, steps=2, observer=None):
        return run_agent(
            user_input="Observe.", model=self.model, context=self.context, system_prompt="Use tools.",
            tool_registry=self.registry, limits=RunLimits(max_steps=steps, retry=RetryPolicy(max_retries=retries)),
            on_event=self.events.append if observer is None else observer, cancel_event=self.cancel,
        )

    def test_runtime_uses_nested_policy_without_new_required_argument(self):
        self.model.generate.side_effect = [temporary_error(), response()]
        result = self.execute(steps=1)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual((result.model_calls, result.usage.reported_calls, result.usage.missing_calls,
                          result.usage.total_tokens), (1, 1, 0, 3))
        self.assertEqual([(event.kind, event.step, event.attempt) for event in self.events[:-1]], [
            ("model_request", 1, 1), ("model_failed", 1, 1), ("model_retry", 1, 1),
            ("model_request", 1, 2), ("model_response", 1, 2),
        ])

    def test_each_step_resets_attempts_and_tool_side_effect_runs_once(self):
        handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record once.", arguments_model=ToolArguments)(handler)
        outputs = iter([temporary_error(), response(tools=True), temporary_error(), response()])
        requests = []
        def generate(messages, tools):
            requests.append((deepcopy(messages), deepcopy(tools)))
            output = next(outputs)
            if isinstance(output, Exception):
                raise output
            return output
        self.model.generate.side_effect = generate
        result = self.execute(retries=1)
        handler.assert_called_once()
        self.assertEqual((result.model_calls, result.tool_calls, result.usage.total_tokens), (2, 1, 6))
        self.assertEqual(requests[0], requests[1])
        self.assertEqual(requests[2], requests[3])
        self.assertEqual([(event.step, event.attempt) for event in self.events if event.kind == "model_request"],
                         [(1, 1), (1, 2), (2, 1), (2, 2)])
        self.assertEqual([event.delay_seconds for event in self.events if event.kind == "model_retry"], [0.5, 0.5])

    def test_wait_cancellation_preserves_existing_tool_feedback_and_usage(self):
        handler = Mock(return_value={"recorded": True})
        self.registry.register(name="record", description="Record once.", arguments_model=ToolArguments)(handler)
        self.model.generate.side_effect = [response(tools=True), temporary_error()]
        def wait(**kwargs):
            self.cancel.set()
            return False
        self.wait.side_effect = wait
        result = self.execute()
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual((result.model_calls, result.tool_calls, result.usage.total_tokens), (1, 1, 3))
        self.assertEqual(result.messages[-1]["role"], "tool")
        handler.assert_called_once()
        self.assertEqual(self.model.generate.call_count, 2)
        self.assertEqual(self.events[-1].kind, "run_finished")

    def test_incomplete_response_does_not_retry(self):
        self.model.generate.return_value = response(finish_reason="length")
        result = self.execute()
        self.assertEqual(result.termination_reason, "model_incomplete")
        self.model.generate.assert_called_once()
        self.wait.assert_not_called()

    def test_request_callback_cancels_before_dispatch(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "model_request":
                self.cancel.set()
        result = self.execute(observer=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.model_calls, 0)
        self.model.generate.assert_not_called()
        self.assertEqual([event.kind for event in self.events], ["model_request", "run_finished"])

