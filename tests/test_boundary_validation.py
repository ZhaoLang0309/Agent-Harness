import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from agent_harness.agent_loop import execute_tool_call
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.validation import parse_json_object, require_positive_integer


class BoundaryValidationTests(unittest.TestCase):
    def test_positive_integer_helper_rejects_coercion(self) -> None:
        self.assertEqual(require_positive_integer(3, name="limit"), 3)
        for value in [True, False, 3.0, "3", 0, -1, None]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "limit"):
                require_positive_integer(value, name="limit")

    def test_json_object_parser_preserves_scalar_types_and_nested_values(self) -> None:
        value = {"integer": 1, "float": 1.5, "boolean": True,
                 "nested": [None, {"text": "  unchanged  "}]}
        parsed = parse_json_object(json.dumps(value))
        self.assertEqual(parsed, value)
        self.assertIs(type(parsed["integer"]), int)
        self.assertIs(type(parsed["float"]), float)
        self.assertIs(type(parsed["boolean"]), bool)

    def test_invalid_json_input_keeps_correlated_failure_without_execution(self) -> None:
        with TemporaryDirectory() as directory:
            context = ToolContext(workspace=Path(directory))
            registry = ToolRegistry()
            handler = Mock(return_value={})
            registry.register(name="test", description="Test", arguments_model=ToolArguments)(handler)
            for raw in [None, 1, b"{}", "", "not json", "null", "[]", '[["key",1]]', '"text"', "true"]:
                with self.subTest(raw=raw):
                    message = execute_tool_call(
                        call_id="call_1", name="test", arguments_json=raw,
                        context=context, tool_registry=registry,
                    )
                    self.assertEqual(message["tool_call_id"], "call_1")
                    self.assertEqual(json.loads(message["content"])["error"]["code"], "invalid_arguments")
            handler.assert_not_called()

    def test_api_key_uses_shared_validation_before_client_construction(self) -> None:
        with patch("agent_harness.providers.deepseek.os.getenv", return_value=None):
            with patch("agent_harness.providers.deepseek.OpenAI") as client:
                for value in [None, "", " \n", 1, True, b"key"]:
                    with self.subTest(value=value), self.assertRaisesRegex(ValueError, "DEEPSEEK_API_KEY"):
                        DeepSeekModel(api_key=value)
                client.assert_not_called()
                model = DeepSeekModel(api_key="test-key")
                self.assertEqual(client.call_args.kwargs["api_key"], "test-key")
                model.close()
