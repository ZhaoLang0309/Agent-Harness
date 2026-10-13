import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness.tool_registry import ToolContext, registry, discover_tools
from agent_harness.tools.edit import EditArguments, edit
from agent_harness.agent_loop import execute_tool_call, run_agent
from agent_harness.workspace import ensure_file_unchanged


def setUpModule() -> None:
    discover_tools()


class EditValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.context = ToolContext(workspace=self.workspace)
        self.target = self.workspace / "sample.txt"
        self.target.write_text("original text\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.assertEqual(self.target.read_text(encoding="utf-8"), "original text\n")

    def test_rejects_empty_or_nonstring_old_text_before_path_resolution(self) -> None:
        for old_text in ["", None, 1, False]:
            with self.subTest(old_text=old_text):
                with patch("agent_harness.tools.edit.resolve_workspace_file",
                           side_effect=FileNotFoundError("Path validation reached")) as resolve:
                    with self.assertRaisesRegex(ValueError, "old_text"):
                        edit(self.context, EditArguments(path="sample.txt", old_text=old_text, new_text="replacement"))
                    resolve.assert_not_called()

    def test_rejects_nonstring_replacement_before_path_resolution(self) -> None:
        for new_text in [None, 1, False, []]:
            with self.subTest(new_text=new_text):
                with patch("agent_harness.tools.edit.resolve_workspace_file") as resolve:
                    with self.assertRaisesRegex(ValueError, "new_text"):
                        edit(self.context, EditArguments(path="sample.txt", old_text="original", new_text=new_text))
                    resolve.assert_not_called()

    def test_valid_text_reaches_shared_path_check(self) -> None:
        for old_text, new_text in [("original", "replacement"), ("original", ""), (" ", ""), ("\n", " ")]:
            with self.subTest(old_text=old_text, new_text=new_text):
                with patch("agent_harness.tools.edit.resolve_workspace_file",
                           side_effect=FileNotFoundError("Path validation reached")) as resolve:
                    with self.assertRaisesRegex(FileNotFoundError, "Path validation reached"):
                        edit(self.context, EditArguments(path="sample.txt", old_text=old_text, new_text=new_text))
                    resolve.assert_called_once_with(self.context, "sample.txt")

    def test_missing_file_raises_without_creating_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            edit(self.context, EditArguments(path="missing.txt", old_text="original", new_text="replacement"))
        self.assertFalse((self.workspace / "missing.txt").exists())


class EditMatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.context = ToolContext(workspace=self.workspace)
        self.target = self.workspace / "sample.txt"

    def assert_rejected_without_changes(self, content: bytes, old_text: str, message: str) -> None:
        self.target.write_bytes(content)
        try:
            with self.assertRaisesRegex(ValueError, message):
                edit(self.context, EditArguments(path="sample.txt", old_text=old_text, new_text="replacement"))
        finally:
            self.assertEqual(self.target.read_bytes(), content)

    def test_missing_text_does_not_modify_file(self) -> None:
        self.assert_rejected_without_changes(b"first\r\nsecond\r\n", "absent", "not found")

    def test_repeated_text_does_not_modify_file(self) -> None:
        self.assert_rejected_without_changes(b"target\r\nother\r\ntarget\r\n", "target", "not unique")

    def test_overlapping_matches_do_not_modify_file(self) -> None:
        self.assert_rejected_without_changes(b"aaa", "aa", "not unique")


class EditExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.context = ToolContext(workspace=self.workspace)
        self.target = self.workspace / "sample.txt"

    def test_exact_replacement_deletion_and_newline_preservation(self) -> None:
        cases = [
            ("alpha middle omega", "alpha", "A", "A middle omega"),
            ("alpha middle omega", "middle", "M", "alpha M omega"),
            ("alpha middle omega", "omega", "Z", "alpha middle Z"),
            ("alpha middle omega", "middle ", "", "alpha omega"),
            ("target", "target", "", ""),
            ("first\r\n你好\r\nlast\r\n", "你好", "世界", "first\r\n世界\r\nlast\r\n"),
            ("a b", " ", "\n", "a\nb"),
        ]
        for content, old, new, expected in cases:
            with self.subTest(content=content, old=old, new=new):
                self.target.write_bytes(content.encode("utf-8"))
                result = edit(self.context, EditArguments(path="sample.txt", old_text=old, new_text=new))
                self.assertEqual(self.target.read_bytes(), expected.encode("utf-8"))
                self.assertEqual(result, {"path": "sample.txt", "replacements": 1, "changed": True})
                self.assertEqual(list(self.workspace.iterdir()), [self.target])

    def test_identical_replacement_skips_write(self) -> None:
        original = b"first\r\ntarget\r\n"
        self.target.write_bytes(original)
        with patch("agent_harness.tools.edit.write_atomic_text") as write:
            result = edit(self.context, EditArguments(path="sample.txt", old_text="target", new_text="target"))
        write.assert_not_called()
        self.assertEqual(result, {"path": "sample.txt", "replacements": 1, "changed": False})
        self.assertEqual(self.target.read_bytes(), original)

    def test_write_failure_propagates_without_success_result(self) -> None:
        self.target.write_bytes(b"target")
        with patch("agent_harness.tools.edit.write_atomic_text", side_effect=PermissionError("Denied")):
            with self.assertRaisesRegex(PermissionError, "Denied"):
                edit(self.context, EditArguments(path="sample.txt", old_text="target", new_text="replacement"))
        self.assertEqual(self.target.read_bytes(), b"target")

    def test_conflict_becomes_tool_feedback_and_preserves_external_update(self) -> None:
        original = "first\r\ntarget\r\n"
        external = b"external update\r\n"
        self.target.write_bytes(original.encode("utf-8"))

        def change_then_check(target, expected_content):
            self.assertEqual(expected_content, original)
            target.write_bytes(external)
            ensure_file_unchanged(target, expected_content)

        with patch("agent_harness.workspace.ensure_file_unchanged", side_effect=change_then_check):
            message = execute_tool_call(
                tool_registry=registry, call_id="edit_conflict", name="edit",
                arguments_json=json.dumps({
                    "path": "sample.txt", "old_text": "target", "new_text": "replacement",
                }), context=self.context,
            )
        self.assertEqual(message["tool_call_id"], "edit_conflict")
        payload = json.loads(message["content"])
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error"]["code"], "file_changed")
        self.assertIn("Read it again before editing", payload["error"]["message"])
        self.assertEqual(self.target.read_bytes(), external)
        self.assertEqual(list(self.workspace.iterdir()), [self.target])

    def test_model_can_reread_and_edit_after_conflict_within_step_budget(self) -> None:
        original = b"Status: draft.\nOwner: initial.\n"
        external = b"Status: review.\nOwner: teammate.\n"
        expected = b"Status: ready.\nOwner: teammate.\n"

        def request(call_id, name, arguments):
            return ChatCompletion(
                id=call_id, object="chat.completion", created=0, model="fake-model",
                choices=[{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "tool_calls": [{
                        "id": call_id, "type": "function", "function": {
                            "name": name, "arguments": json.dumps(arguments),
                        },
                    }],
                }}],
            )

        for limit in [1, 4]:
            with self.subTest(limit=limit):
                self.target.write_bytes(original)
                checks, requests, events = [], [], []

                def change_once_then_check(target, expected_content):
                    checks.append(expected_content)
                    if len(checks) == 1:
                        target.write_bytes(external)
                    ensure_file_unchanged(target, expected_content)

                test = self

                class FakeModel:
                    def generate(self, messages, *, tools=None):
                        step = len(requests)
                        requests.append(step)
                        if step == 0:
                            return request("edit_stale", "edit", {
                                "path": "sample.txt", "old_text": "Status: draft.",
                                "new_text": "Status: ready.",
                            })
                        payload = json.loads(messages[-1]["content"])
                        if step == 1:
                            test.assertFalse(payload["success"])
                            test.assertEqual(payload["error"]["code"], "file_changed")
                            test.assertEqual(test.target.read_bytes(), external)
                            return request("read_current", "read", {"path": "sample.txt"})
                        if step == 2:
                            test.assertTrue(payload["success"])
                            test.assertIn("Status: review.", payload["result"]["content"])
                            test.assertIn("Owner: teammate.", payload["result"]["content"])
                            return request("edit_current", "edit", {
                                "path": "sample.txt", "old_text": "Status: review.",
                                "new_text": "Status: ready.",
                            })
                        test.assertEqual(step, 3)
                        test.assertTrue(payload["success"])
                        test.assertEqual(test.target.read_bytes(), expected)
                        return ChatCompletion(
                            id="done", object="chat.completion", created=0, model="fake-model",
                            choices=[{"index": 0, "finish_reason": "stop", "message": {
                                "role": "assistant", "content": "Updated status and preserved owner.",
                            }}],
                        )

                with patch("agent_harness.workspace.ensure_file_unchanged", side_effect=change_once_then_check):
                    result = run_agent(
                        limits=RunLimits(max_steps=limit),
                        system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Update status while preserving other content.",
                        model=FakeModel(), context=self.context,
                        on_event=events.append,
                    )
                self.assertEqual(result.model_calls, limit)
                self.assertEqual(len(requests), limit)
                self.assertEqual(result.termination_reason,
                                 "max_steps_exceeded" if limit == 1 else "completed")
                self.assertEqual(self.target.read_bytes(), external if limit == 1 else expected)
                self.assertEqual([event.success for event in events if event.kind == "tool_finished"],
                                 [False] if limit == 1 else [False, True, True])
                self.assertEqual(checks, [original.decode()] if limit == 1 else
                                 [original.decode(), external.decode()])
                self.assertEqual(list(self.workspace.iterdir()), [self.target])

    def test_agent_dispatches_edit_and_records_success(self) -> None:
        self.target.write_bytes(b"first\r\ntarget\r\n")
        request = ChatCompletion(
            id="edit_request", object="chat.completion", created=0, model="fake-model",
            choices=[{
                "index": 0, "finish_reason": "tool_calls",
                "message": {"role": "assistant", "tool_calls": [{
                    "id": "edit_001", "type": "function",
                    "function": {"name": "edit", "arguments": json.dumps({
                        "path": "sample.txt", "old_text": "target", "new_text": "replacement",
                    })},
                }]},
            }],
        )
        answer = ChatCompletion(
            id="edit_answer", object="chat.completion", created=0, model="fake-model",
            choices=[{"index": 0, "finish_reason": "stop",
                      "message": {"role": "assistant", "content": "Edited sample.txt."}}],
        )
        responses = iter([request, answer])
        test = self

        class FakeModel:
            def generate(self, messages, *, tools=None):
                test.assertIn("edit", {tool["function"]["name"] for tool in tools})
                if messages[-1]["role"] == "tool":
                    payload = json.loads(messages[-1]["content"])
                    test.assertTrue(payload["success"])
                    test.assertTrue(payload["result"]["changed"])
                return next(responses)

        events = []
        result = run_agent(
            limits=RunLimits(max_steps=2),
            system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Replace target in sample.txt.", model=FakeModel(),
            context=self.context,  on_event=events.append,
        )
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.model_calls, 2)
        self.assertEqual(self.target.read_bytes(), b"first\r\nreplacement\r\n")
        self.assertEqual(result.messages[-2]["tool_call_id"], "edit_001")
        self.assertEqual([event.kind for event in events], [
            "model_request", "model_response", "tool_started", "tool_finished", "model_request", "model_response", "run_finished",
        ])
        finished = next(event for event in events if event.kind == "tool_finished")
        self.assertTrue(finished.success)


if __name__ == "__main__":
    unittest.main()
