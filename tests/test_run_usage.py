import io
import json
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

from openai.types.chat import ChatCompletion
from pydantic import ValidationError

from agent_harness.agent_loop import AgentRun, run_agent
from agent_harness.run_state import RunState
from agent_harness.cli_output import format_run_summary, print_event
from agent_harness.config import RunLimits
from agent_harness.event import RunFinishedEvent
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.usage import RunUsage, accumulate_usage


def response(*, usage=None, calls=0, incomplete=False):
    message = {"role": "assistant", "content": "Done"}
    if calls:
        message = {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"call_{i}", "type": "function", "function": {
                "name": "missing", "arguments": "{}",
            }} for i in range(calls)
        ]}
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake",
        usage=usage, choices=[{"index": 0, "message": message,
                               "finish_reason": "length" if incomplete else "tool_calls" if calls else "stop"}],
    )


REPORTED = {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}


class RunUsageTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(self.workspace)
        self.model = Mock()
        self.events = []
        self.cancel = Event()

    def execute(self, *, limits=None, observer=True, previous=None):
        return run_agent(
            user_input="Observe.", system_prompt="Use tools.", model=self.model,
            context=self.context, tool_registry=ToolRegistry(),
            limits=limits or RunLimits(), cancel_event=self.cancel,
            previous_run=previous,
            on_event=self.events.append if observer is True else observer if observer else None,
        )

    def assert_usage(self, run, expected):
        self.assertEqual(run.usage, expected)
        self.assertEqual(run.usage.reported_calls + run.usage.missing_calls, run.model_calls)
        finished = [event for event in self.events if event.kind == "run_finished"]
        if finished:
            self.assertEqual(finished[-1].usage, run.usage)

    def test_usage_fields_are_strict_nonnegative_and_frozen(self):
        for field in RunUsage.model_fields:
            for value in [-1, True, 1.5, "1", None]:
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    RunUsage(**{field: value})
        with self.assertRaises(ValidationError):
            RunUsage(extra=0)
        usage = RunUsage()
        with self.assertRaises(ValidationError):
            usage.total_tokens = 1

    def test_accumulation_preserves_inputs_and_distinguishes_zero_from_missing(self):
        usage = RunUsage()
        for data in [REPORTED, None, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}]:
            completion = response(usage=data)
            before = completion.model_dump()
            original = usage.model_dump()
            updated = accumulate_usage(usage, completion)
            self.assertEqual(usage.model_dump(), original)
            self.assertEqual(completion.model_dump(), before)
            self.assertIsNot(updated, usage)
            usage = updated
        self.assertEqual(usage, RunUsage(**REPORTED, reported_calls=2, missing_calls=1))

    def test_all_regular_termination_paths_include_usage(self):
        for reason, responses, limits in [
            ("completed", [response(usage=REPORTED)], RunLimits()),
            ("model_incomplete", [response(usage=REPORTED, incomplete=True)], RunLimits()),
            ("tool_budget_exceeded", [response(usage=REPORTED, calls=2)], RunLimits(max_tool_calls=1)),
            ("max_steps_exceeded", [response(usage=REPORTED, calls=1)], RunLimits(max_steps=1)),
        ]:
            with self.subTest(reason=reason):
                self.events.clear()
                self.model.generate.side_effect = responses
                run = self.execute(limits=limits)
                self.assertEqual(run.termination_reason, reason)
                self.assert_usage(run, RunUsage(**REPORTED, reported_calls=1))

    def test_mixed_usage_accumulates_without_an_event_observer(self):
        for observer in [False, True]:
            with self.subTest(observer=observer):
                self.events.clear()
                self.model.generate.side_effect = [response(usage=REPORTED, calls=1), response()]
                run = self.execute(observer=observer)
                self.assert_usage(run, RunUsage(**REPORTED, reported_calls=1, missing_calls=1))

    def test_prestart_and_request_callback_cancellation_keep_zero_usage(self):
        for prestart in [False, True]:
            with self.subTest(prestart=prestart):
                self.cancel.clear()
                self.events.clear()
                self.model.reset_mock()
                if prestart:
                    self.cancel.set()

                def observe(event):
                    self.events.append(event)
                    if event.kind == "model_request":
                        self.cancel.set()

                run = self.execute(observer=observe)
                self.assertEqual(run.termination_reason, "cancelled")
                self.assert_usage(run, RunUsage())
                self.model.generate.assert_not_called()

    def test_all_cancellation_checkpoints_keep_accumulated_usage(self):
        for checkpoint in ["model_response", "tool_started", "tool_finished", "second_request"]:
            with self.subTest(checkpoint=checkpoint):
                self.cancel.clear()
                self.events.clear()
                self.model.generate.side_effect = [response(usage=REPORTED, calls=2)]

                def observe(event):
                    self.events.append(event)
                    if event.kind == checkpoint or (
                        checkpoint == "second_request" and event.kind == "model_request" and event.step == 2
                    ):
                        self.cancel.set()

                run = self.execute(observer=observe)
                self.assertEqual(run.termination_reason, "cancelled")
                self.assert_usage(run, RunUsage(**REPORTED, reported_calls=1))

    def test_cancel_helper_carries_given_usage(self):
        usage = RunUsage(**REPORTED, reported_calls=1)
        run = RunState(
            messages=[], model_calls=1, tool_calls=0, run_id="run_a",
            on_event=self.events.append, usage=usage,
        ).cancel()
        self.assert_usage(run, usage)

    def test_usage_resets_after_session_restore(self):
        self.model.generate.return_value = response(usage=REPORTED)
        first = self.execute()
        path = self.workspace / "session.json"
        save_session(path=path, run=first)
        restored = load_session(path=path)
        self.assertEqual(restored.usage, first.usage)
        self.model.generate.return_value = response()
        second = self.execute(previous=restored)
        self.assert_usage(second, RunUsage(missing_calls=1))
        self.assertEqual(restored.usage, first.usage)

    def test_legacy_missing_or_null_usage_loads_as_unavailable(self):
        run = AgentRun("Done", "completed", 1, [
            {"role": "system", "content": "Use tools."},
            {"role": "user", "content": "Observe."},
            {"role": "assistant", "content": "Done"},
        ])
        path = self.workspace / "session.json"
        save_session(path=path, run=run)
        data = json.loads(path.read_text())
        self.assertIsNone(load_session(path=path).usage)
        del data["run"]["usage"]
        path.write_text(json.dumps(data))
        self.assertIsNone(load_session(path=path).usage)

    def test_session_rejects_mismatched_usage_counts_before_overwriting(self):
        self.model.generate.return_value = response(usage=REPORTED)
        valid = self.execute()
        path = self.workspace / "session.json"
        save_session(path=path, run=valid)
        saved = path.read_bytes()
        for usage in [RunUsage(), RunUsage(reported_calls=2)]:
            valid.usage = usage
            with self.subTest(usage=usage), self.assertRaisesRegex(ValueError, "Usage call counts must match model_calls"):
                save_session(path=path, run=valid)
            self.assertEqual(path.read_bytes(), saved)

    def test_summary_distinguishes_reported_usage_coverage_and_legacy_records(self):
        run = AgentRun("Done", "completed", 3, [], usage=RunUsage(**REPORTED, reported_calls=1, missing_calls=2))
        self.assertIn("reported tokens: prompt=7, completion=3, total=10; usage coverage: 1/3", format_run_summary(run))
        run.usage = None
        self.assertIn("token usage: unavailable", format_run_summary(run))
        run.model_calls = 0
        run.usage = RunUsage()
        self.assertIn("usage coverage: 0/0", format_run_summary(run))

    def test_finished_event_usage_serializes_as_json_object(self):
        usage = RunUsage(**REPORTED, reported_calls=1)
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            print_event(RunFinishedEvent("run_a", 1, "completed", usage=usage))
        self.assertEqual(json.loads(stderr.getvalue())["usage"], usage.model_dump())
