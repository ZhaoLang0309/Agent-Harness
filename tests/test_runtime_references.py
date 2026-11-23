"""Transient references affect requests and budgets, never conversation history."""

import unittest
from pathlib import Path
from unittest.mock import Mock

from agent_harness.agent_loop import run_agent
from agent_harness.config import RunLimits
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.compaction import CompactionPolicy
from agent_harness.async_agent_loop import run_agent_async
import asyncio
from threading import Event
from unittest.mock import AsyncMock
from test_async_runtime import response


class ReferenceTests(unittest.TestCase):
    def run_turn(self, model, **options):
        return run_agent(user_input="Original question", system_prompt="Stable", model=model,
                         context=ToolContext(Path.cwd()), tool_registry=ToolRegistry(),
                         limits=options.pop("limits", RunLimits()), **options)

    def test_reference_is_request_only_and_does_not_reappear_next_turn(self):
        requests = []
        model = Mock(generate=lambda **kwargs: (requests.append(kwargs["messages"]), response())[1])
        first = self.run_turn(model, reference_text="PRIVATE SOURCE BODY")
        self.assertIn("PRIVATE SOURCE BODY", str(requests[0]))
        self.assertNotIn("PRIVATE SOURCE BODY", str(first.messages))
        self.assertEqual(first.messages[1]["content"], "Original question")
        self.run_turn(model, previous_run=first)
        self.assertNotIn("PRIVATE SOURCE BODY", str(requests[1]))

    def test_reference_counts_toward_input_budget(self):
        model = Mock()
        result = self.run_turn(model, reference_text="large evidence " * 1000,
                               limits=RunLimits(max_input_tokens=100))
        self.assertEqual(result.termination_reason, "context_limit_exceeded")
        model.generate.assert_not_called()

    def test_compaction_measures_reference_and_preserves_latest_question(self):
        model = Mock(generate=Mock(return_value=response()))
        first = self.run_turn(model)
        first.messages[1]["content"] = "old history " * 5000
        second = self.run_turn(model, previous_run=first, reference_text="current evidence",
            limits=RunLimits(max_input_tokens=400, compaction=CompactionPolicy(mode="drop_oldest_turns", keep_recent_completed_turns=0)))
        self.assertEqual(second.termination_reason, "completed")
        request = model.generate.call_args.kwargs["messages"]
        self.assertNotIn("old history", str(request))
        self.assertIn("current evidence", str(request))
        self.assertNotIn("current evidence", str(second.messages))

    def test_reference_is_in_every_tool_step_without_breaking_pairing(self):
        model = Mock(generate=Mock(side_effect=[response(("not_registered", {})), response()]))
        result = self.run_turn(model, reference_text="evidence across steps")
        self.assertEqual(result.termination_reason, "completed")
        for call in model.generate.call_args_list:
            self.assertIn("evidence across steps", str(call.kwargs["messages"]))
        self.assertNotIn("evidence across steps", str(result.messages))


class AsyncReferenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_runs_do_not_exchange_evidence(self):
        seen = []

        async def generate(messages, *, tools):
            seen.append(str(messages))
            await asyncio.sleep(0)
            return response()

        async def run(text):
            return await run_agent_async(user_input="Question", system_prompt="Stable", model=Mock(generate=generate),
                context=ToolContext(Path.cwd()), tool_registry=ToolRegistry(), limits=RunLimits(), reference_text=text)

        runs = await asyncio.gather(run("UNIQUE_A"), run("UNIQUE_B"))
        self.assertEqual(sum("UNIQUE_A" in text for text in seen), 1)
        self.assertEqual(sum("UNIQUE_B" in text for text in seen), 1)
        self.assertTrue(all("UNIQUE_" not in str(run.messages) for run in runs))

    async def test_pre_cancel_does_not_send_reference_or_call_model(self):
        signal = Event()
        signal.set()
        model = Mock(generate=AsyncMock())
        result = await run_agent_async(user_input="Question", system_prompt="Stable", model=model,
            context=ToolContext(Path.cwd()), tool_registry=ToolRegistry(), limits=RunLimits(),
            reference_text="secret", cancel_event=signal)
        self.assertEqual(result.termination_reason, "cancelled")
        model.generate.assert_not_called()

    async def test_context_invalidation_pairs_remaining_tools_and_preserves_counters(self):
        from agent_harness.history_validation import validate_request_history
        from agent_harness.tool_registry import ToolArguments

        valid = Event()
        valid.set()
        registry = ToolRegistry()

        @registry.register(name="invalidate", description="Invalidate context", arguments_model=ToolArguments)
        def invalidate(context, arguments):
            valid.clear()
            return {}

        forbidden = Mock(return_value={})
        registry.register(name="later", description="Later action", arguments_model=ToolArguments)(forbidden)
        model = Mock(generate=AsyncMock(return_value=response(("invalidate", {}), ("later", {}))))
        result = await run_agent_async(user_input="Question", system_prompt="Stable", model=model,
            context=ToolContext(Path.cwd()), tool_registry=registry, limits=RunLimits(), context_valid=valid.is_set)
        self.assertEqual((result.termination_reason, result.model_calls, result.tool_calls),
                         ("context_invalidated", 1, 1))
        self.assertIn("context_invalidated", result.messages[-1]["content"])
        validate_request_history(result.messages)
        forbidden.assert_not_called()
