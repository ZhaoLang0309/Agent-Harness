"""Deterministic recovery drills; all model responses and failures are local."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from agent_harness.agent_loop import run_agent
from agent_harness.config import RunLimits
from agent_harness.permissions import PermissionDecision
from agent_harness.tool_recovery import ToolRecoveryPolicy
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.trace import serialize_agent_event
from test_async_runtime import response


class Arguments(ToolArguments):
    value: int
    label: str = "default"


class ToolRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"written": True})
        self.registry.register(name="write", description="Write", arguments_model=Arguments)(self.handler)
        self.model = Mock()
        self.events = []
        self.requests = []

    def run_turn(self, plans, *, policy=ToolRecoveryPolicy(max_recoveries=2), **kwargs):
        plans = iter(plans)
        def generate(**request):
            self.requests.append(deepcopy(request["messages"]))
            return next(plans)
        self.model.generate.side_effect = generate
        return run_agent(
            user_input="Task", system_prompt="System", model=self.model,
            context=ToolContext(self.root), tool_registry=self.registry,
            limits=kwargs.pop("limits", RunLimits()), on_event=self.events.append,
            tool_recovery_policy=policy, **kwargs,
        )

    def feedback(self, result):
        return [json.loads(m["content"]) for m in result.messages if m["role"] == "tool"]

    def test_invalid_arguments_repaired_on_next_model_step(self):
        permission = Mock(return_value=PermissionDecision(allowed=True, reason="Allow"))
        result = self.run_turn([
            response(("write", {"value": "bad"})), response(("write", {"value": 2})), response(),
        ], permission_policy=permission)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual((result.model_calls, result.tool_calls), (3, 2))
        self.assertEqual(self.feedback(result)[0]["error"]["code"], "invalid_arguments")
        self.assertEqual(self.requests[1][-1]["role"], "tool")
        self.handler.assert_called_once()
        permission.assert_called_once()
        decisions = [e for e in self.events if e.kind == "tool_recovery"]
        self.assertEqual([(e.action, e.recoveries_used) for e in decisions], [("repair", 1)])

    def test_recovery_exhaustion_pairs_remaining_batch_without_handlers(self):
        result = self.run_turn([
            response(("missing", {})),
            response(("missing", {}), ("write", {"value": 2})),
        ], policy=ToolRecoveryPolicy(max_recoveries=1))
        self.assertEqual(result.termination_reason, "tool_recovery_exhausted")
        self.assertEqual((result.model_calls, result.tool_calls), (2, 2))
        self.assertEqual([f["error"]["code"] for f in self.feedback(result)],
                         ["unknown_tool", "unknown_tool", "tool_recovery_skipped"])
        self.handler.assert_not_called()
        from agent_harness.history_validation import validate_request_history
        validate_request_history(result.messages)

    def test_denial_stops_before_model_can_route_to_another_tool(self):
        policy = Mock(return_value=PermissionDecision(allowed=False, reason="Do not write"))
        result = self.run_turn([response(("write", {"value": 2})), response()], permission_policy=policy)
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual(self.model.generate.call_count, 1)
        self.assertEqual(self.feedback(result)[0]["error"]["code"], "tool_denied")
        self.handler.assert_not_called()

    def test_successful_action_is_not_replayed_even_with_defaults_and_new_call_id(self):
        first = response(("write", {"value": 2}))
        second = response(("write", {"label": "default", "value": 2}))
        second.choices[0].message.tool_calls[0].id = "different_call"
        result = self.run_turn([first, second, response()])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual(self.feedback(result)[-1]["error"]["code"], "tool_replay_blocked")
        self.handler.assert_called_once()

    def test_handler_argument_mutation_cannot_change_the_success_fingerprint(self):
        def mutate(context, arguments):
            arguments.value = 99
            return {"written": True}
        self.handler.side_effect = mutate
        result = self.run_turn([response(("write", {"value": 2})),
                                response(("write", {"value": 2})), response()])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.handler.assert_called_once()

    def test_uncertain_failure_after_side_effect_is_not_replayed(self):
        def write_then_fail(context, arguments):
            with (context.workspace / "actions.txt").open("a") as stream:
                stream.write("written\n")
            raise OSError("Lost execution acknowledgement")
        self.handler.side_effect = write_then_fail
        result = self.run_turn([response(("write", {"value": 2})), response(("write", {"value": 2}))])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual((self.root / "actions.txt").read_text(), "written\n")
        self.assertEqual(self.model.generate.call_count, 1)

    def test_explicit_retry_safe_handler_failure_allows_model_directed_retry(self):
        handler = Mock(side_effect=[OSError("Transient read"), {"value": 2}])
        self.registry.register(name="read_safe", description="Read", arguments_model=Arguments,
                               retry_safe=True)(handler)
        result = self.run_turn([response(("read_safe", {"value": 2})),
                                response(("read_safe", {"value": 2})), response()])
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(handler.call_count, 2)
        self.assertEqual(self.requests[1][-1]["role"], "tool")

    def test_zero_budget_stops_on_first_error_and_default_behavior_is_unchanged(self):
        result = self.run_turn([response(("missing", {}))], policy=ToolRecoveryPolicy(max_recoveries=0))
        self.assertEqual(result.termination_reason, "tool_recovery_exhausted")
        result = self.run_turn([response(("write", {"value": 2})),
                                response(("write", {"value": 2})), response()], policy=None)
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(self.handler.call_count, 2)

    def test_step_and_tool_budgets_still_take_precedence(self):
        result = self.run_turn([response(("missing", {}))], limits=RunLimits(max_steps=1))
        self.assertEqual(result.termination_reason, "max_steps_exceeded")
        result = self.run_turn([response(("missing", {}), ("write", {"value": 2}))],
                                limits=RunLimits(max_tool_calls=1))
        self.assertEqual(result.termination_reason, "tool_budget_exceeded")
        self.assertEqual(result.tool_calls, 0)
        self.handler.assert_not_called()

    def test_safe_flag_is_preserved_by_selection_and_is_strict(self):
        self.registry.register(name="safe", description="Read", arguments_model=Arguments,
                               retry_safe=True)(self.handler)
        self.assertTrue(self.registry.select(["safe"]).get("safe").retry_safe)
        for value in [1, "true", None]:
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                self.registry.register(name="bad", description="Bad", arguments_model=Arguments,
                                       retry_safe=value)

    def test_recovery_budget_rejects_invalid_values(self):
        for value in [-1, True, 1.5, "2"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                ToolRecoveryPolicy(max_recoveries=value)

    def test_invalid_policy_fails_before_model_or_events(self):
        for policy in [{"max_recoveries": 1}, 1, object()]:
            with self.subTest(policy=policy), self.assertRaises(TypeError):
                self.run_turn([], policy=policy)
        self.model.generate.assert_not_called()
        self.assertEqual(self.events, [])

    def test_distinct_validated_actions_are_not_overblocked(self):
        result = self.run_turn([response(("write", {"value": 2})),
                                response(("write", {"value": 3})), response()])
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(self.handler.call_count, 2)

    def test_handler_value_error_is_not_mistaken_for_pre_execution_validation(self):
        self.handler.side_effect = ValueError("Failure after handler entry")
        result = self.run_turn([response(("write", {"value": 2})), response()])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual(self.feedback(result)[0]["error"]["code"], "invalid_arguments")
        self.assertEqual(self.model.generate.call_count, 1)

    def test_successful_sibling_is_not_replayed_after_a_repairable_error(self):
        result = self.run_turn([
            response(("write", {"value": 2}), ("write", {"value": "bad"})),
            response(("write", {"value": 2}), ("write", {"value": 3})),
        ])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        self.assertEqual((result.model_calls, result.tool_calls), (2, 3))
        self.handler.assert_called_once()
        self.assertEqual([f.get("error", {}).get("code") for f in self.feedback(result)],
                         [None, "invalid_arguments", "tool_replay_blocked", "tool_recovery_skipped"])

    def test_success_does_not_reset_total_recovery_budget(self):
        result = self.run_turn([
            response(("missing", {})), response(("write", {"value": 2})),
            response(("write", {"value": "bad"})),
        ], policy=ToolRecoveryPolicy(max_recoveries=1))
        self.assertEqual(result.termination_reason, "tool_recovery_exhausted")
        self.handler.assert_called_once()

    def test_repeated_read_observations_are_allowed_only_for_explicit_safe_tools(self):
        read = Mock(return_value={"value": 2})
        self.registry.register(name="safe", description="Read", arguments_model=Arguments, retry_safe=True)(read)
        result = self.run_turn([response(("safe", {"value": 2})), response(("safe", {"value": 2})), response()])
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(read.call_count, 2)

    def test_policy_denial_is_terminal_even_for_retry_safe_tools(self):
        handler = Mock(side_effect=PermissionError("No access"))
        self.registry.register(name="safe", description="Read", arguments_model=Arguments, retry_safe=True)(handler)
        result = self.run_turn([response(("safe", {"value": 2})), response()])
        self.assertEqual(result.termination_reason, "tool_recovery_stopped")
        handler.assert_called_once()

    def test_recovery_events_are_correlated_ordered_and_jsonl_serializable(self):
        self.run_turn([response(("missing", {}))], policy=ToolRecoveryPolicy(max_recoveries=0))
        self.assertEqual([e.kind for e in self.events],
                         ["model_request", "model_response", "tool_started", "tool_finished", "tool_recovery", "run_finished"])
        event = self.events[-2]
        self.assertEqual(event.run_id, self.events[-1].run_id)
        self.assertEqual((event.step, event.call_id, event.error_code, event.action, event.recoveries_used),
                         (1, "call_0", "unknown_tool", "stop", 0))
        self.assertEqual(json.loads(serialize_agent_event(event))["kind"], "tool_recovery")

    def test_cancel_from_recovery_observer_wins_and_pairs_skipped_calls(self):
        from threading import Event
        signal = Event()
        def observe(event):
            self.events.append(event)
            if event.kind == "tool_recovery":
                signal.set()
        self.events = []
        self.model.generate.return_value = response(("missing", {}), ("write", {"value": 2}))
        result = run_agent(
            user_input="Task", system_prompt="System", model=self.model, context=ToolContext(self.root),
            tool_registry=self.registry, limits=RunLimits(), cancel_event=signal,
            tool_recovery_policy=ToolRecoveryPolicy(max_recoveries=0), on_event=observe,
        )
        self.assertEqual(result.termination_reason, "cancelled")
        self.assertEqual(self.feedback(result)[-1]["error"]["code"], "cancelled")
        self.handler.assert_not_called()

    def test_ledger_is_fresh_for_each_run_and_completed_continuation(self):
        policy = ToolRecoveryPolicy(max_recoveries=1)
        first = self.run_turn([response(("missing", {})), response(("write", {"value": 2})), response()], policy=policy)
        second = self.run_turn([response(("missing", {})), response(("write", {"value": 2})), response()],
                               policy=policy, previous_run=first)
        self.assertEqual(second.termination_reason, "completed")
        self.assertEqual(self.handler.call_count, 2)

    def test_programming_and_policy_errors_still_propagate(self):
        self.handler.side_effect = RuntimeError("Bug")
        with self.assertRaises(RuntimeError):
            self.run_turn([response(("write", {"value": 2}))])
        self.handler.reset_mock(side_effect=True)
        policy = Mock(side_effect=ValueError("Policy failure"))
        with self.assertRaisesRegex(ValueError, "Policy failure"):
            self.run_turn([response(("write", {"value": 2}))], permission_policy=policy)
        self.handler.assert_not_called()

    def test_model_retry_does_not_repeat_successful_tool_or_consume_repair_budget(self):
        from agent_harness.providers.base import ModelError
        from agent_harness.retry import RetryPolicy
        plans = iter([response(("write", {"value": 2})),
                      ModelError(message="Transient", category="connection", retryable=True, status_code=None),
                      response()])
        def generate(**kwargs):
            item = next(plans)
            if isinstance(item, Exception):
                raise item
            return item
        self.model.generate.side_effect = generate
        result = run_agent(
            user_input="Task", system_prompt="System", model=self.model, context=ToolContext(self.root),
            tool_registry=self.registry, limits=RunLimits(retry=RetryPolicy(max_retries=1, base_delay_seconds=0.0)),
            tool_recovery_policy=ToolRecoveryPolicy(max_recoveries=0), on_event=self.events.append,
        )
        self.assertEqual((result.termination_reason, result.model_calls, result.tool_calls), ("completed", 2, 1))
        self.handler.assert_called_once()
        self.assertFalse(any(e.kind == "tool_recovery" for e in self.events))
