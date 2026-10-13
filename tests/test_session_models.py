import json
import unittest
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import ValidationError

from agent_harness.agent_loop import AgentRun
from agent_harness.session import _validate_session_payload, load_session, save_session
from agent_harness.session_schema import SessionPayload


def payload():
    return {
        "version": 1,
        "run": asdict(AgentRun("Done", "completed", 1, [
            {"role": "system", "content": "Answer clearly."},
            {"role": "user", "content": "Task"},
            {"role": "assistant", "content": "Done"},
        ])),
    }


class SessionModelTests(unittest.TestCase):
    def test_strict_version_and_counters_reject_coercion(self) -> None:
        for field in ["version", "model_calls", "tool_calls"]:
            for value in [True, False, "1", 1.0]:
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    data = payload()
                    (data if field == "version" else data["run"])[field] = value
                    _validate_session_payload(data)

    def test_unknown_envelope_fields_and_missing_run_fields_are_rejected(self) -> None:
        for extra_at in ["envelope", "run"]:
            data = payload()
            (data if extra_at == "envelope" else data["run"])["unknown"] = 1
            with self.subTest(extra_at=extra_at), self.assertRaises(ValidationError):
                _validate_session_payload(data)
        for field in payload()["run"]:
            if field == "usage":
                continue
            data = payload()
            del data["run"][field]
            with self.subTest(field=field), self.assertRaises(ValidationError):
                _validate_session_payload(data)

    def test_nested_errors_identify_the_invalid_field(self) -> None:
        data = payload()
        data["run"]["messages"].insert(2, {
            "role": "assistant", "tool_calls": [{
                "id": "call_1", "type": "function",
                "function": {"name": "read", "arguments": 42},
            }],
        })
        with self.assertRaises(ValidationError) as raised:
            _validate_session_payload(data)
        errors = raised.exception.errors()
        self.assertTrue(any(error["loc"][-1] == "arguments" for error in errors))

    def test_answer_and_history_boundary_rules_still_apply(self) -> None:
        for change in ["prompt", "first_role", "answer", "last_role"]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                data = payload()
                if change == "prompt":
                    data["run"]["messages"][0]["content"] = " "
                elif change == "first_role":
                    data["run"]["messages"][0]["role"] = "user"
                elif change == "answer":
                    data["run"]["answer"] = "Different"
                else:
                    data["run"]["messages"][-1]["role"] = "user"
                _validate_session_payload(data)

    def test_optional_fields_and_message_extras_round_trip_unchanged(self) -> None:
        for optional in ["absent", None, []]:
            with self.subTest(optional=optional):
                data = payload()
                data["run"]["messages"][1]["name"] = "learner"
                data["run"]["messages"][-1]["refusal"] = None
                if optional != "absent":
                    data["run"]["messages"][-1]["tool_calls"] = optional
                snapshot = deepcopy(data)
                validated = _validate_session_payload(data)
                self.assertIsInstance(validated, SessionPayload)
                self.assertEqual(validated.model_dump(exclude_unset=True), snapshot)
                self.assertEqual(data, snapshot)
                with TemporaryDirectory() as directory:
                    path = Path(directory) / "session.json"
                    path.write_text(json.dumps(data), encoding="utf-8")
                    restored = load_session(path=path)
                    save_session(path=path, run=restored)
                    self.assertEqual(json.loads(path.read_text(encoding="utf-8")), snapshot)

    def test_function_calls_preserve_absent_content_and_invalid_argument_json(self) -> None:
        data = payload()
        data["run"]["messages"][2:2] = [
            {"role": "assistant", "tool_calls": [{
                "id": "call_1", "type": "function", "extra": "preserved",
                "function": {"name": "read", "arguments": "invalid JSON", "extra": None},
            }]},
            {"role": "tool", "tool_call_id": "call_1", "content": '{"success":false}'},
        ]
        data["run"]["tool_calls"] = 1
        validated = _validate_session_payload(data)
        self.assertEqual(validated.model_dump(exclude_unset=True), data)

    def test_model_layer_does_not_replace_pairing_state_machine(self) -> None:
        data = payload()
        data["run"]["messages"][2:2] = [
            {"role": "assistant", "tool_calls": [{
                "id": "call_1", "type": "function", "function": {"name": "read", "arguments": "{}"},
            }]},
            {"role": "tool", "tool_call_id": "wrong_call", "content": "{}"},
        ]
        SessionPayload.model_validate(data)
        with self.assertRaisesRegex(ValueError, "pending"):
            _validate_session_payload(data)
