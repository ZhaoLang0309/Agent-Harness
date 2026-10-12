import json
import unittest
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_harness.agent_loop import AgentRun
from agent_harness.session import _validate_session_payload, load_session, save_session


def completed_run(answer="Done") -> AgentRun:
    return AgentRun(
        answer=answer, termination_reason="completed", model_calls=1, tool_calls=0,
        messages=[
            {"role": "system", "content": "Answer clearly."},
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": answer},
        ],
    )


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "session.json"
        self.payload = {"version": 1, "run": asdict(completed_run())}

    def test_valid_payload_accepts_empty_answer_and_absent_or_empty_tool_calls(self) -> None:
        for answer in ["", "Done", "Résumé 会话"]:
            for calls in [None, []]:
                with self.subTest(answer=answer, calls=calls):
                    payload = {"version": 1, "run": asdict(completed_run(answer))}
                    if calls is not None:
                        payload["run"]["messages"][-1]["tool_calls"] = calls
                    _validate_session_payload(payload)

    def test_invalid_root_and_run_shapes_raise_value_error(self) -> None:
        for payload in [None, [], {}, {"version": 1}, {"version": 1, "run": None},
                        {"version": 1, "run": {}}]:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                _validate_session_payload(payload)

    def test_invalid_values_and_messages_raise_value_error(self) -> None:
        changes = [
            ("version", True), ("version", 2), ("answer", None),
            ("termination_reason", "max_steps_exceeded"),
            ("model_calls", True), ("model_calls", 0), ("tool_calls", False),
            ("tool_calls", -1), ("messages", None), ("messages", []),
            ("messages", [{"role": "system"}, "invalid", {"role": "assistant"}]),
        ]
        for key, value in changes:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                payload = deepcopy(self.payload)
                (payload if key == "version" else payload["run"])[key] = value
                _validate_session_payload(payload)
        changes = [(0, "role", "user"), (0, "content", " "), (1, "role", []),
                   (1, "role", "unknown"), (2, "role", "tool"),
                   (2, "content", "Different"), (2, "tool_calls", [{"id": "pending"}])]
        for index, key, value in changes:
            with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                payload = deepcopy(self.payload)
                payload["run"]["messages"][index][key] = value
                _validate_session_payload(payload)

    def test_save_load_round_trip_and_overwrite(self) -> None:
        for answer in ["First answer", "Résumé 会话", ""]:
            with self.subTest(answer=answer):
                run = completed_run(answer)
                snapshot = deepcopy(run)
                save_session(path=self.path, run=run)
                loaded = load_session(path=self.path)
                self.assertIsInstance(loaded, AgentRun)
                self.assertEqual(loaded, run)
                self.assertEqual(run, snapshot)
                self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                                 {"version": 1, "run": asdict(run)})
                self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_missing_file_and_invalid_json_propagate(self) -> None:
        with self.assertRaises(FileNotFoundError):
            load_session(path=self.path)
        self.path.write_text("not json", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            load_session(path=self.path)

    def test_invalid_run_preserves_existing_file(self) -> None:
        self.path.write_bytes(b"original")
        run = completed_run()
        run.termination_reason = "model_incomplete"
        with self.assertRaises(ValueError):
            save_session(path=self.path, run=run)
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_serialization_failure_preserves_existing_file(self) -> None:
        self.path.write_bytes(b"original")
        run = completed_run()
        run.messages[1]["extra"] = float("nan")
        with self.assertRaises(ValueError):
            save_session(path=self.path, run=run)
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_replace_failure_preserves_original_and_removes_temporary_file(self) -> None:
        self.path.write_bytes(b"original")

        def fail_replace(source, target):
            self.assertEqual(Path(source).parent, self.directory)
            self.assertEqual(Path(target), self.path)
            self.assertEqual(json.loads(Path(source).read_text(encoding="utf-8")), self.payload)
            raise OSError("Replace failed")

        with patch("agent_harness.session.os.replace", side_effect=fail_replace) as replace:
            with self.assertRaisesRegex(OSError, "Replace failed"):
                save_session(path=self.path, run=completed_run())
        replace.assert_called_once()
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertEqual(list(self.directory.iterdir()), [self.path])

    def test_missing_parent_is_not_created(self) -> None:
        missing = self.directory / "missing"
        with self.assertRaises((OSError, ValueError)):
            save_session(path=missing / "session.json", run=completed_run())
        self.assertFalse(missing.exists())
