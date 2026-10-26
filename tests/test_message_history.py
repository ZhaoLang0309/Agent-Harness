import json
import unittest
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import TypeAdapter

from agent_harness.agent_loop import AgentRun
from agent_harness.history_validation import validate_history_protocol
from agent_harness.session import _validate_session_payload, load_session
from agent_harness.session_schema import SessionMessage


MESSAGE_ADAPTER = TypeAdapter(list[SessionMessage])


def validate_history(messages):
    validate_history_protocol(MESSAGE_ADAPTER.validate_python(messages))


SYSTEM = {"role": "system", "content": "Answer clearly."}
USER = {"role": "user", "content": "Task"}
FINAL = {"role": "assistant", "content": "Done"}


def call(call_id):
    return {"id": call_id, "type": "function",
            "function": {"name": "read", "arguments": "not valid JSON"}}


def request(*ids):
    return {"role": "assistant", "tool_calls": [call(call_id) for call_id in ids]}


def result(call_id):
    return {"role": "tool", "tool_call_id": call_id, "content": '{"success":false}'}


class MessageHistoryTests(unittest.TestCase):
    def test_direct_and_multiturn_completion_with_optional_empty_calls(self) -> None:
        for calls in ["absent", None, []]:
            with self.subTest(calls=calls):
                final = deepcopy(FINAL)
                if calls != "absent":
                    final["tool_calls"] = calls
                validate_history([SYSTEM, USER, final])
                validate_history([SYSTEM, USER, final, USER, final])

    def test_multiple_results_may_arrive_out_of_order(self) -> None:
        messages = [SYSTEM, USER, request("a", "b"), result("b"), result("a"), FINAL]
        snapshot = deepcopy(messages)
        validate_history(messages)
        self.assertEqual(messages, snapshot)

    def test_call_ids_can_repeat_after_a_batch_finishes(self) -> None:
        for middle in [[], [FINAL, USER]]:
            with self.subTest(middle=middle):
                validate_history([
                    SYSTEM, USER, request("a"), result("a"),
                    *middle, request("a"), result("a"), FINAL,
                ])

    def test_incomplete_misordered_and_unmatched_histories_are_rejected(self) -> None:
        cases = [
            [SYSTEM, USER],
            [SYSTEM, FINAL],
            [SYSTEM, USER, USER, FINAL],
            [SYSTEM, USER, FINAL, FINAL],
            [SYSTEM, USER, SYSTEM, FINAL],
            [SYSTEM, USER, result("a"), FINAL],
            [SYSTEM, USER, request("a", "b"), result("a"), FINAL],
            [SYSTEM, USER, request("a", "b"), result("a"), result("a"), FINAL],
            [SYSTEM, USER, request("a"), result("unknown"), FINAL],
            [SYSTEM, USER, request("a"), result("a")],
        ]
        for index, messages in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ValueError):
                validate_history(messages)

    def test_invalid_message_fields_are_rejected(self) -> None:
        cases = [[SYSTEM, USER, {"role": "assistant"}, USER, FINAL]]
        for calls in [False, 0, "", {}, "invalid"]:
            cases.append([SYSTEM, USER, {**FINAL, "tool_calls": calls}])
        for content in [None, [], 1]:
            cases.append([SYSTEM, {"role": "user", "content": content}, FINAL])
            cases.append([SYSTEM, USER, {"role": "assistant", "content": content}])
        for content in [1, []]:
            cases.append([SYSTEM, USER, {**request("a"), "content": content}, result("a"), FINAL])
        for change in [{"id": " "}, {"id": 1}, {"type": "custom"},
                       {"function": {}}, {"function": {"name": "read", "arguments": 1}}]:
            bad = {**call("a"), **change}
            cases.append([SYSTEM, USER, {"role": "assistant", "tool_calls": [bad]}, result("a"), FINAL])
        cases.append([SYSTEM, USER, request("a", "a"), result("a"), FINAL])
        for field, value in [("content", None), ("tool_call_id", 1)]:
            cases.append([SYSTEM, USER, request("a"), {**result("a"), field: value}, FINAL])
        for index, messages in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ValueError):
                validate_history(messages)

    def test_payload_validation_rejects_unpaired_tools(self) -> None:
        run = AgentRun("Done", "completed", 1,
                       [SYSTEM, USER, request("a", "b"), result("a"), FINAL], tool_calls=1)
        with self.assertRaises(ValueError):
            _validate_session_payload({"version": 1, "run": asdict(run)})

    def test_loading_rejects_unpaired_tools_with_value_error(self) -> None:
        run = AgentRun("Done", "completed", 1,
                       [SYSTEM, USER, request("a"), FINAL], tool_calls=0)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps({"version": 1, "run": asdict(run)}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_session(path=path)
