import json
import unittest
from pathlib import Path
from subprocess import PIPE
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pydantic import BaseModel, ValidationError

from agent_harness.agent_loop import execute_tool_call
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry, discover_tools, registry
from agent_harness.tools.bash import BashArguments, bash
from agent_harness.tools.edit import EditArguments
from agent_harness.tools.read import ReadArguments


class ToolArgumentTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))
        discover_tools()

    def test_builtin_declarations_come_from_the_parameter_models(self) -> None:
        for name, model in [("bash", BashArguments), ("read", ReadArguments), ("edit", EditArguments)]:
            with self.subTest(name=name):
                definition = registry.get(name)
                self.assertIs(definition.arguments_model, model)
                schema = definition.to_api_tool()["function"]["parameters"]
                self.assertEqual(schema, model.model_json_schema())
                self.assertFalse(schema["additionalProperties"])

    def test_defaults_and_boundaries_are_shared_with_schema(self) -> None:
        read = ReadArguments(path="sample.txt")
        self.assertEqual((read.offset, read.limit), (1, 200))
        self.assertEqual(BashArguments(command="printf hello").timeout_seconds, 30)
        for model, data in [(ReadArguments, {"path": "sample.txt", "limit": 500}),
                            (BashArguments, {"command": "printf hello", "timeout_seconds": 120})]:
            model(**data)
        for model, data in [(ReadArguments, {"path": "sample.txt", "limit": 501}),
                            (BashArguments, {"command": "printf hello", "timeout_seconds": 121})]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                model(**data)

    def test_integer_fields_reject_bool_string_float_and_nonpositive_values(self) -> None:
        for model, field, base in [
            (ReadArguments, "offset", {"path": "sample.txt"}),
            (ReadArguments, "limit", {"path": "sample.txt"}),
            (BashArguments, "timeout_seconds", {"command": "printf hello"}),
        ]:
            for value in [True, False, "2", 2.0, 0, -1]:
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    model(**base, **{field: value})

    def test_strings_preserve_edit_whitespace_and_empty_replacement(self) -> None:
        values = EditArguments(path="sample.txt", old_text=" \n", new_text="")
        self.assertEqual(values.old_text, " \n")
        self.assertEqual(values.new_text, "")
        for data in [{"path": "sample.txt", "old_text": "", "new_text": ""},
                     {"path": "sample.txt", "old_text": "x", "new_text": None}]:
            with self.subTest(data=data), self.assertRaises(ValidationError):
                EditArguments(**data)
        for text in [None, 1, "", " \t"]:
            with self.subTest(text=text), self.assertRaises(ValidationError):
                BashArguments(command=text)
            with self.subTest(path=text), self.assertRaises(ValidationError):
                ReadArguments(path=text)

    def test_validation_failure_prevents_handler_execution(self) -> None:
        selected = ToolRegistry()
        handler = Mock(return_value={})
        selected.register(name="read", description="Read", arguments_model=ReadArguments)(handler)
        for data in [{}, {"path": "sample.txt", "unknown": 1},
                     {"path": "sample.txt", "offset": True}, {"path": "sample.txt", "limit": 501}]:
            with self.subTest(data=data):
                message = execute_tool_call(
                    call_id="call_1", name="read", arguments_json=json.dumps(data),
                    context=self.context, tool_registry=selected,
                )
                payload = json.loads(message["content"])
                self.assertFalse(payload["success"])
                self.assertEqual(payload["error"]["code"], "invalid_arguments")
        handler.assert_not_called()

    def test_dispatch_passes_a_validated_model_with_defaults_once(self) -> None:
        selected = ToolRegistry()
        handler = Mock(return_value={"observed": True})
        selected.register(name="read", description="Read", arguments_model=ReadArguments)(handler)
        message = execute_tool_call(
            call_id="call_1", name="read", arguments_json='{"path":"sample.txt"}',
            context=self.context, tool_registry=selected,
        )
        handler.assert_called_once()
        context, arguments = handler.call_args.args
        self.assertIs(context, self.context)
        self.assertIsInstance(arguments, ReadArguments)
        self.assertEqual(arguments.model_dump(), {"path": "sample.txt", "offset": 1, "limit": 200})
        self.assertTrue(json.loads(message["content"])["success"])

    def test_argument_models_validate_defaults_and_forbid_extra_fields(self) -> None:
        class InvalidDefaults(ToolArguments):
            count: int = "invalid"

        with self.assertRaises(ValidationError):
            InvalidDefaults()
        with self.assertRaises(ValidationError):
            ReadArguments(path="sample.txt", context={})

    def test_programming_errors_inside_validated_handler_propagate(self) -> None:
        selected = ToolRegistry()
        handler = Mock(side_effect=TypeError("Programming error"))
        selected.register(name="read", description="Read", arguments_model=ReadArguments)(handler)
        with self.assertRaisesRegex(TypeError, "Programming error"):
            execute_tool_call(
                call_id="call_1", name="read", arguments_json='{"path":"sample.txt"}',
                context=self.context, tool_registry=selected,
            )
        handler.assert_called_once()

    def test_registration_rejects_nonargument_models(self) -> None:
        for model in [{}, BaseModel, ReadArguments(path="sample.txt")]:
            with self.subTest(model=model), self.assertRaises(TypeError):
                ToolRegistry().register(name="test", description="Test", arguments_model=model)

    def test_bash_uses_validated_command_and_timeout(self) -> None:
        arguments = BashArguments(command=" printf hello ", timeout_seconds=2)
        process = Mock(returncode=0)
        process.poll.side_effect = [None, 0]
        output = Mock(finished=True)
        output.stdout.text = "hello"
        output.stderr.text = ""
        output.stdout.truncated = False
        output.stderr.truncated = False
        with patch("agent_harness.tools.bash.subprocess.Popen", return_value=process) as execute:
            with patch("agent_harness.tools.bash.ProcessOutputCollector", return_value=output):
                result = bash(self.context, arguments)
        self.assertEqual(execute.call_args.args[0], ["/bin/bash", "-c", " printf hello "])
        self.assertEqual(execute.call_args.kwargs["stdout"], PIPE)
        self.assertEqual(execute.call_args.kwargs["stderr"], PIPE)
        self.assertTrue(execute.call_args.kwargs["start_new_session"])
        for unsupported in ["capture_output", "timeout", "check"]:
            self.assertNotIn(unsupported, execute.call_args.kwargs)
        self.assertLessEqual(output.drain_once.call_args.kwargs["timeout"], 0.1)
        self.assertEqual(execute.call_args.kwargs["bufsize"], 0)
        self.assertNotIn("text", execute.call_args.kwargs)
        process.communicate.assert_not_called()
        self.assertEqual(execute.call_args.kwargs["cwd"], self.context.workspace)
        self.assertEqual(result["stdout"], "hello")
        self.assertFalse(result["cancelled"])
