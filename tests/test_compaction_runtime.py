import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

from openai.types.chat import ChatCompletion

from agent_harness.agent_loop import run_agent
from agent_harness.compaction import CompactionPolicy
from agent_harness.config import RunLimits
from agent_harness.context import ContextEstimate
from agent_harness.providers.base import ModelError
from agent_harness.retry import RetryPolicy
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event


def estimate(tokens):
    return ContextEstimate(estimated_input_tokens=tokens, method="fake-v1")


def response():
    return ChatCompletion(
        id="fake", object="chat.completion", created=0, model="fake",
        choices=[{"index": 0, "finish_reason": "stop",
                  "message": {"role": "assistant", "content": "Done"}}],
    )


class CompactionRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.previous = AgentRun("Old answer", "completed", 1, [
            {"role": "system", "content": "System"},
            {"role": "user", "content": "Old task"},
            {"role": "assistant", "content": "Old answer"},
        ])
        self.original = deepcopy(self.previous)
        self.model = Mock()
        self.model.generate.return_value = response()
        self.estimator = Mock()
        self.estimator.estimate.side_effect = [estimate(100), estimate(5)]
        self.events = []
        self.cancel = Event()

    def run_turn(self, *, observer=None, retries=0):
        return run_agent(
            user_input="Current", system_prompt="System", model=self.model,
            context=ToolContext(self.workspace), tool_registry=ToolRegistry(),
            limits=RunLimits(
                max_input_tokens=10,
                compaction=CompactionPolicy(mode="drop_oldest_turns", keep_recent_completed_turns=0),
                retry=RetryPolicy(max_retries=retries, base_delay_seconds=0, max_delay_seconds=0),
            ),
            previous_run=self.previous, context_estimator=self.estimator,
            cancel_event=self.cancel, on_event=observer or self.events.append,
        )

    def test_success_commits_minimal_history_and_correlated_event_before_request(self):
        result = self.run_turn()
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual((result.model_calls, result.tool_calls), (1, 0))
        self.assertEqual([m["content"] for m in result.messages], ["System", "Current", "Done"])
        self.assertEqual(self.previous, self.original)
        self.assertEqual([e.kind for e in self.events], [
            "context_estimated", "context_compacted", "model_request", "model_response", "run_finished",
        ])
        compacted, request = self.events[1:3]
        self.assertEqual((compacted.step, request.step), (1, 1))
        self.assertEqual(compacted.run_id, request.run_id)
        self.assertEqual(json.loads(serialize_agent_event(event=compacted)), {
            "kind": "context_compacted", "run_id": compacted.run_id, "step": 1,
            "removed_turns": 1, "estimated_input_tokens_before": 100,
            "estimated_input_tokens_after": 5, "method": "fake-v1",
        })
        self.assertEqual(result.usage.missing_calls, 1)
        self.assertEqual(result.usage.prompt_tokens, 0)

    def test_no_fitting_candidate_keeps_original_and_does_not_request(self):
        self.estimator.estimate.side_effect = [estimate(100), estimate(11)]
        result = self.run_turn()
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        self.assertEqual(result.messages[:-1], self.original.messages)
        self.assertEqual((result.model_calls, result.tool_calls), (0, 0))
        self.model.generate.assert_not_called()
        self.assertNotIn("context_compacted", [e.kind for e in self.events])

    def test_cancellation_during_candidate_estimate_keeps_original(self):
        def measure(**kwargs):
            if self.estimator.estimate.call_count == 2:
                self.cancel.set()
            return estimate(100 if self.estimator.estimate.call_count == 1 else 5)
        self.estimator.estimate.side_effect = measure
        result = self.run_turn()
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(result.messages[:-1], self.original.messages)
        self.model.generate.assert_not_called()
        self.assertNotIn("context_compacted", [e.kind for e in self.events])

    def test_cancellation_from_compacted_event_preserves_committed_history(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "context_compacted":
                self.cancel.set()
        result = self.run_turn(observer=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual([m["content"] for m in result.messages], ["System", "Current"])
        self.assertEqual(result.model_calls, 0)
        self.model.generate.assert_not_called()

    def test_cancellation_from_initial_event_prevents_compaction(self):
        def observe(event):
            self.events.append(event)
            if event.kind == "context_estimated":
                self.cancel.set()
        result = self.run_turn(observer=observe)
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(self.estimator.estimate.call_count, 1)
        self.assertEqual(result.messages[:-1], self.original.messages)
        self.model.generate.assert_not_called()

    def test_retry_reuses_compacted_history_without_reestimating(self):
        self.model.generate.side_effect = [
            ModelError("temporary", category="timeout", retryable=True), response(),
        ]
        result = self.run_turn(retries=1)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(self.estimator.estimate.call_count, 2)
        self.assertEqual(self.model.generate.call_count, 2)
        self.assertEqual(sum(e.kind == "context_compacted" for e in self.events), 1)
        first, second = self.model.generate.call_args_list
        self.assertEqual(first, second)

    def test_estimator_exception_propagates_without_request_or_prior_run_mutation(self):
        error = ValueError("candidate failed")
        self.estimator.estimate.side_effect = [estimate(100), error]
        with self.assertRaises(ValueError) as caught:
            self.run_turn()
        self.assertIs(caught.exception, error)
        self.assertEqual(self.previous, self.original)
        self.model.generate.assert_not_called()

    def test_compacted_observer_exception_propagates_before_request(self):
        error = RuntimeError("observer failed")
        def observe(event):
            if event.kind == "context_compacted":
                raise error
        with self.assertRaises(RuntimeError) as caught:
            self.run_turn(observer=observe)
        self.assertIs(caught.exception, error)
        self.model.generate.assert_not_called()
        self.assertEqual(self.previous, self.original)

    def test_compacted_completion_round_trips_version_one_session(self):
        result = self.run_turn()
        path = self.workspace / "session.json"
        save_session(path=path, run=result)
        loaded = load_session(path=path)
        self.assertEqual(loaded, result)
        self.assertEqual(json.loads(path.read_text())["version"], 1)
        self.assertNotIn("Old task", path.read_text())
