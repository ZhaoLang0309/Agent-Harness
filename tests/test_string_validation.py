import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from agent_harness.agent_loop import execute_tool_call, run_agent
from agent_harness.config import RunLimits
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.validation import require_nonblank_string


class StringValidationTests(unittest.TestCase):
    def test_shared_validation_rejects_invalid_types_and_blank_values(self) -> None:
        for value in [None, True, 1, b"text", [], {}, "", " \t\n"]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "prompt"):
                require_nonblank_string(value, name="prompt")

    def test_validation_preserves_whitespace_and_unicode(self) -> None:
        for value in ["hello", "  hello\n", "Résumé"]:
            with self.subTest(value=value):
                self.assertEqual(require_nonblank_string(value, name="prompt"), value)

    def test_invalid_call_ids_raise_before_registry_access(self) -> None:
        with TemporaryDirectory() as directory:
            context = ToolContext(workspace=Path(directory))
            registry = Mock(spec=ToolRegistry)
            for call_id in [None, 1, "", " \n"]:
                with self.subTest(call_id=call_id), self.assertRaisesRegex(ValueError, "call_id"):
                    execute_tool_call(call_id=call_id, name="read", arguments_json="{}",
                                      context=context, tool_registry=registry)
            registry.get.assert_not_called()

    def test_invalid_names_keep_correlated_unknown_tool_feedback(self) -> None:
        with TemporaryDirectory() as directory:
            context = ToolContext(workspace=Path(directory))
            registry = Mock(spec=ToolRegistry)
            for name in [None, 1, "", " \n"]:
                with self.subTest(name=name):
                    message = execute_tool_call(call_id="call_1", name=name, arguments_json="{}",
                                                context=context, tool_registry=registry)
                    self.assertEqual(message["tool_call_id"], "call_1")
                    payload = json.loads(message["content"])
                    self.assertEqual(payload["error"]["code"], "unknown_tool")
            registry.get.assert_not_called()

    def test_invalid_run_strings_fail_before_events_or_model_requests(self) -> None:
        with TemporaryDirectory() as directory:
            context = ToolContext(workspace=Path(directory))
            for field in ["user_input", "system_prompt"]:
                for value in [None, 1, "", " \n"]:
                    with self.subTest(field=field, value=value):
                        model, events = Mock(), []
                        values = {"user_input": "Task", "system_prompt": "Answer clearly.", field: value}
                        with self.assertRaisesRegex(ValueError, field):
                            run_agent(**values, model=model, context=context, limits=RunLimits(),
                                      tool_registry=ToolRegistry(), on_event=events.append)
                        model.generate.assert_not_called()
                        self.assertEqual(events, [])
