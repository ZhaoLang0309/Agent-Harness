import importlib
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from threading import Event
from unittest.mock import Mock, patch

from agent_harness.context import ContextEstimate


SYSTEM = {"role": "system", "content": "System", "provider_extra": {"items": [1]}}


def request_history(*completed):
    messages = [deepcopy(SYSTEM)]
    for label in completed:
        messages.extend([
            {"role": "user", "content": label},
            {"role": "assistant", "content": f"Answer {label}"},
        ])
    messages.append({"role": "user", "content": "Current"})
    return messages


def estimate(tokens):
    return ContextEstimate(estimated_input_tokens=tokens, method="fake-v1")


class RequestHistoryTests(unittest.TestCase):
    def setUp(self):
        self.validation = importlib.import_module("agent_harness.history_validation")
        self.history = importlib.import_module("agent_harness.history")

    def test_plain_current_turn_is_a_valid_request(self):
        self.validation.validate_request_history(request_history())

    def test_only_system_and_completed_boundary_are_not_requests(self):
        for messages in [[deepcopy(SYSTEM)], request_history("Old")[:-1]]:
            with self.subTest(messages=messages), self.assertRaises(ValueError):
                self.validation.validate_request_history(messages)

    def test_split_follows_user_boundaries_and_preserves_system_once(self):
        messages = request_history("A", "B")
        system, turns = self.history.split_context_turns(messages=messages)
        self.assertEqual(system, messages[0])
        self.assertEqual(turns, [messages[1:3], messages[3:5], messages[5:]])

    def test_split_does_not_alias_nested_input(self):
        messages = request_history("A")
        original = deepcopy(messages)
        system, turns = self.history.split_context_turns(messages=messages)
        system["provider_extra"]["items"].append(2)
        turns[0][0]["content"] = "Changed"
        self.assertEqual(messages, original)

    def test_multi_tool_current_turn_remains_one_group(self):
        messages = request_history("Old")
        messages.extend([
            {"role": "assistant", "tool_calls": [
                {"id": call_id, "type": "function", "function": {"name": "record", "arguments": "invalid JSON"}}
                for call_id in ["one", "two"]
            ]},
            {"role": "tool", "tool_call_id": "two", "content": '{"success":false}'},
            {"role": "tool", "tool_call_id": "one", "content": '{"success":true}'},
        ])
        _, turns = self.history.split_context_turns(messages=messages)
        self.assertEqual(turns[-1], messages[3:])
        with self.assertRaises(ValueError):
            self.validation.validate_request_history(messages[:-1])


class CompactionTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module("agent_harness.compaction")
        self.estimator = Mock()
        self.estimator.estimate.return_value = estimate(5)
        self.cancel = Event()

    def compact(self, messages, *, keep=1, initial=100):
        return self.module.compact_old_turns(
            messages=messages, tools=[], estimator=self.estimator,
            initial_estimate=estimate(initial), max_input_tokens=10,
            keep_recent_completed_turns=keep, cancel_event=self.cancel,
        )

    def test_zero_retention_drops_completed_turn_but_keeps_current(self):
        messages = request_history("Old")
        result = self.compact(messages, keep=0)
        self.assertEqual(result.removed_turns, 1)
        self.assertEqual(result.messages, [messages[0], messages[-1]])

    def test_one_retained_completed_turn_is_additional_to_current(self):
        messages = request_history("Recent")
        result = self.compact(messages, keep=1)
        self.assertEqual(result.removed_turns, 0)
        self.assertEqual(result.messages, messages)
        self.estimator.estimate.assert_not_called()

    def test_first_fitting_candidate_removes_only_one_oldest_turn(self):
        messages = request_history("A", "B", "C")
        original = deepcopy(messages)
        result = self.compact(messages, keep=1)
        self.assertEqual(result.removed_turns, 1)
        self.assertEqual(result.messages, [messages[0]] + messages[3:])
        self.estimator.estimate.assert_called_once()
        self.assertEqual(messages, original)

    def test_search_stops_before_protected_turns_even_if_next_candidate_would_fit(self):
        messages = request_history("A", "B", "C")
        self.estimator.estimate.side_effect = [estimate(100), estimate(100), estimate(1)]
        result = self.compact(messages, keep=1)
        self.assertEqual(result.removed_turns, 0)
        self.assertEqual(result.messages, messages)
        self.assertEqual(self.estimator.estimate.call_count, 2)

    def test_more_protected_turns_than_available_is_safe(self):
        messages = request_history("A")
        result = self.compact(messages, keep=9)
        self.assertEqual(result.messages, messages)
        self.assertEqual(result.removed_turns, 0)
        self.estimator.estimate.assert_not_called()

    def test_current_only_history_cannot_be_removed(self):
        messages = request_history()
        result = self.compact(messages, keep=0)
        self.assertEqual(result.messages, messages)
        self.assertEqual(result.removed_turns, 0)
        self.estimator.estimate.assert_not_called()

    def test_unchanged_results_are_independent_copies(self):
        for initial, keep in [(5, 1), (100, 9), (100, 1)]:
            with self.subTest(initial=initial, keep=keep):
                messages = request_history("A", "B")
                original = deepcopy(messages)
                self.estimator.estimate.return_value = estimate(100)
                result = self.compact(messages, keep=keep, initial=initial)
                self.assertEqual(result.removed_turns, 0)
                result.messages[0]["provider_extra"]["items"].append(2)
                self.assertEqual(messages, original)

    def test_successful_candidate_is_independent_of_input(self):
        messages = request_history("A", "B")
        original = deepcopy(messages)
        result = self.compact(messages)
        self.assertGreater(result.removed_turns, 0)
        result.messages[0]["provider_extra"]["items"].append(2)
        result.messages[-1]["content"] = "Changed"
        self.assertEqual(messages, original)

    def test_estimator_error_preserves_original_history(self):
        messages = request_history("A", "B")
        original = deepcopy(messages)
        error = ValueError("estimate failed")
        self.estimator.estimate.side_effect = error
        with self.assertRaises(ValueError) as caught:
            self.compact(messages)
        self.assertIs(caught.exception, error)
        self.assertEqual(messages, original)

    def test_pre_cancel_does_not_estimate_or_mutate(self):
        messages = request_history("A", "B")
        original = deepcopy(messages)
        self.cancel.set()
        self.assertIsNone(self.compact(messages))
        self.estimator.estimate.assert_not_called()
        self.assertEqual(messages, original)

    def test_cancel_during_estimate_does_not_commit_candidate(self):
        messages = request_history("A", "B")
        original = deepcopy(messages)
        def cancelled(**kwargs):
            self.cancel.set()
            return estimate(1)
        self.estimator.estimate.side_effect = cancelled
        self.assertIsNone(self.compact(messages))
        self.assertEqual(messages, original)


class CompactionIntegrationTests(unittest.TestCase):
    def test_cli_budget_without_compaction_reaches_runtime(self):
        cli = importlib.import_module("agent_harness.cli")
        state = importlib.import_module("agent_harness.run_state")
        with patch.object(cli, "load_dotenv"), patch.object(cli, "discover_tools"), \
             patch.object(cli, "DeepSeekModel"), \
             patch.object(cli, "run_cli_turn", return_value=state.AgentRun("Done", "completed", 1, [])) as turn, \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["run", "Task", "--max-input-tokens", "10"]), 0)
        self.assertEqual(turn.call_args.kwargs["limits"].max_input_tokens, 10)

    def test_enabled_compaction_requires_input_budget(self):
        config = importlib.import_module("agent_harness.config")
        compaction = importlib.import_module("agent_harness.compaction")
        with self.assertRaises(ValueError):
            config.RunLimits(compaction=compaction.CompactionPolicy(mode="drop_oldest_turns"))

    def test_compacted_event_uses_public_removed_turns_field(self):
        events = importlib.import_module("agent_harness.event")
        event = events.ContextCompactedEvent(
            run_id="run", step=1, removed_turns=1,
            estimated_input_tokens_before=100, estimated_input_tokens_after=5, method="fake-v1",
        )
        self.assertEqual(event.removed_turns, 1)

    def test_cli_passes_context_configuration_into_run_limits(self):
        cli = importlib.import_module("agent_harness.cli")
        state = importlib.import_module("agent_harness.run_state")
        with patch.object(cli, "load_dotenv"), patch.object(cli, "discover_tools"), \
             patch.object(cli, "DeepSeekModel") as model, \
             patch.object(cli, "run_cli_turn", return_value=state.AgentRun("Done", "completed", 1, [])) as turn, \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main([
                "run", "Task", "--max-input-tokens", "10",
                "--context-compaction", "drop_oldest_turns", "--keep-recent-completed-turns", "0",
            ]), 0)
        limits = turn.call_args.kwargs["limits"]
        self.assertEqual(limits.max_input_tokens, 10)
        self.assertEqual(limits.compaction.mode, "drop_oldest_turns")
        self.assertEqual(limits.compaction.keep_recent_completed_turns, 0)
        model.return_value.close.assert_called_once()

    def test_cli_rejects_compaction_without_budget_before_client_creation(self):
        cli = importlib.import_module("agent_harness.cli")
        state = importlib.import_module("agent_harness.run_state")
        with patch.object(cli, "load_dotenv"), patch.object(cli, "discover_tools"), \
             patch.object(cli, "DeepSeekModel") as model, \
             patch.object(cli, "run_cli_turn", return_value=state.AgentRun("Done", "completed", 1, [])) as turn, \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["run", "Task", "--context-compaction", "drop_oldest_turns"]), 1)
        model.assert_not_called()
        turn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
