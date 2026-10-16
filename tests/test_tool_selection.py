import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.tool_registry import ToolArguments, ToolRegistry


class SelectionArguments(ToolArguments):
    path: str = "sample.txt"


def make_registry():
    registry = ToolRegistry()
    handlers = {}
    for name in ["read", "edit"]:
        def handler(context, arguments):
            return {"path": arguments.path}
        handlers[name] = Mock(side_effect=handler)
        registry.register(
            name=name, description=f"Test {name}",
            arguments_model=SelectionArguments,
        )(handlers[name])
    return registry, handlers


class RegistrySelectionTests(unittest.TestCase):
    def test_selection_preserves_order_and_handlers_without_mutating_source(self) -> None:
        registry, handlers = make_registry()
        snapshot = registry.api_tools()
        selected = registry.select(["edit", "read"])
        self.assertIsInstance(selected, ToolRegistry)
        self.assertIsNot(selected, registry)
        self.assertEqual([tool["function"]["name"] for tool in selected.api_tools()], ["edit", "read"])
        self.assertIs(selected.get("read").handler, handlers["read"])
        self.assertEqual(registry.api_tools(), snapshot)
        self.assertEqual([tool["function"]["name"] for tool in registry.select(["read"]).api_tools()], ["read"])

    def test_empty_selection_returns_new_empty_registry(self) -> None:
        registry, _ = make_registry()
        selected = registry.select([])
        self.assertIsInstance(selected, ToolRegistry)
        self.assertEqual(selected.api_tools(), [])
        self.assertEqual(len(registry.api_tools()), 2)

    def test_selection_copies_nested_declarations(self) -> None:
        registry, _ = make_registry()
        selected = registry.select(["read"])
        declarations = selected.api_tools()
        declarations[0]["function"]["parameters"]["properties"]["path"]["type"] = "integer"
        self.assertEqual(selected.get("read").parameters["properties"]["path"]["type"], "string")
        self.assertEqual(registry.get("read").parameters["properties"]["path"]["type"], "string")

    def test_invalid_names_raise_value_error_and_preserve_source(self) -> None:
        registry, _ = make_registry()
        snapshot = registry.api_tools()
        for names in [["read", "read"], ["missing"], [""], [" "], [None], [1], [False]]:
            with self.subTest(names=names):
                with self.assertRaises(ValueError):
                    registry.select(names)
                self.assertEqual(registry.api_tools(), snapshot)


class CLIToolSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = self.enterContext(TemporaryDirectory())
        self.registry, self.handlers = make_registry()
        self.model = Mock()
        self.enterContext(patch.object(cli, "registry", self.registry))
        self.enterContext(patch.object(cli, "discover_tools"))
        self.enterContext(patch.object(cli, "load_dotenv"))
        self.enterContext(patch.object(cli, "DeepSeekModel", return_value=self.model))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))

    def test_default_empty_and_named_selection_reach_both_entries(self) -> None:
        for command in ["run", "chat"]:
            for options, names in [([], ["read", "edit"]), (["--tools"], []), (["--tools", "read"], ["read"])]:
                with self.subTest(command=command, options=options):
                    self.model.reset_mock()
                    argv = [command] + (["Task"] if command == "run" else [])
                    argv += ["--workspace", self.directory] + options
                    with patch.object(cli, "run_cli_turn", return_value=AgentRun("Done", "completed", 1, [])) as run:
                        with patch.object(cli, "run_interactive", return_value=0) as chat:
                            self.assertEqual(cli.main(argv), 0)
                    entry = run if command == "run" else chat
                    selected = entry.call_args.kwargs["tool_registry"]
                    self.assertEqual([tool["function"]["name"] for tool in selected.api_tools()], names)
                    self.assertEqual(len(self.registry.api_tools()), 2)
                    self.model.close.assert_called_once()

    def test_invalid_selection_reports_error_before_model_execution(self) -> None:
        for names in [["missing"], ["read", "read"]]:
            with self.subTest(names=names):
                self.model.reset_mock()
                with patch.object(cli, "run_cli_turn") as run:
                    self.assertEqual(cli.main(["run", "Task", "--workspace", self.directory, "--tools", *names]), 1)
                run.assert_not_called()
                self.model.close.assert_called_once()
                self.assertIn("Error:", self.stderr.getvalue())

    def test_real_loop_declares_and_executes_only_selected_tools(self) -> None:
        requests = []
        responses = iter([
            ChatCompletion(id="tools", object="chat.completion", created=0, model="fake-model", choices=[{
                "index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "tool_calls": [
                    {"id": name, "type": "function", "function": {"name": name, "arguments": "{}"}}
                    for name in ["read", "edit"]
                ]},
            }]),
            ChatCompletion(id="final", object="chat.completion", created=0, model="fake-model", choices=[{
                "index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Done"},
            }]),
        ])

        def generate(messages, *, tools):
            requests.append(deepcopy({"messages": messages, "tools": tools}))
            return next(responses)

        self.model.generate.side_effect = generate
        self.assertEqual(cli.main(["run", "Task", "--workspace", self.directory, "--approval-mode", "allow", "--tools", "read"]), 0)
        for request in requests:
            self.assertEqual([tool["function"]["name"] for tool in request["tools"]], ["read"])
        observations = [json.loads(message["content"]) for message in requests[1]["messages"] if message["role"] == "tool"]
        self.assertTrue(observations[0]["success"])
        self.assertEqual(observations[1]["error"]["code"], "unknown_tool")
        self.handlers["read"].assert_called_once()
        self.handlers["edit"].assert_not_called()
