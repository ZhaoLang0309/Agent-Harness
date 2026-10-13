import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness.agent_loop import run_agent
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry


def completion(name: str | None = None) -> ChatCompletion:
    message = {"role": "assistant", "content": "Done" if name is None else None}
    if name is not None:
        message["tool_calls"] = [{
            "id": "call_1", "type": "function",
            "function": {"name": name, "arguments": "{}"},
        }]
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": "stop" if name is None else "tool_calls",
                  "message": message}],
    )


class RuntimeConfigurationTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory())
        self.context = ToolContext(workspace=Path(directory))

    def test_custom_prompt_and_empty_registry_allow_direct_completion(self) -> None:
        model = Mock()
        model.generate.return_value = completion()
        prompt = "Explain scientific data clearly."
        result = run_agent(
            limits=RunLimits(),
            user_input="Describe your task.", model=model, context=self.context,
            system_prompt=prompt, tool_registry=ToolRegistry(),
        )
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.messages[0], {"role": "system", "content": prompt})
        self.assertEqual(model.generate.call_args.kwargs["tools"], [])

    def test_empty_registry_rejects_a_builtin_tool(self) -> None:
        model = Mock()
        model.generate.side_effect = [completion("read"), completion()]
        result = run_agent(
            limits=RunLimits(),
            user_input="Inspect files.", model=model, context=self.context,
            system_prompt="Answer questions.", tool_registry=ToolRegistry(),
        )
        payload = json.loads(result.messages[-2]["content"])
        self.assertEqual(payload["error"]["code"], "unknown_tool")
        self.assertEqual(result.tool_calls, 1)

    def test_same_tool_name_in_separate_registries_dispatches_separately(self) -> None:
        for label in ["first", "second"]:
            with self.subTest(label=label):
                registry = ToolRegistry()

                @registry.register(name="inspect", description=label,
                                   arguments_model=ToolArguments)
                def inspect(context, arguments):
                    self.assertIsNot(context, self.context)
                    self.assertEqual(context.workspace, self.context.workspace)
                    self.assertIsNone(context.cancel_event)
                    return {"source": label}

                model = Mock()
                requests = []
                responses = iter([completion("inspect"), completion()])

                def generate(messages, *, tools):
                    requests.append(deepcopy({"messages": messages, "tools": tools}))
                    return next(responses)

                model.generate.side_effect = generate
                with patch.object(registry, "api_tools", wraps=registry.api_tools) as declarations:
                    result = run_agent(
                        limits=RunLimits(),
                        user_input="Inspect.", model=model, context=self.context,
                        system_prompt=label, tool_registry=registry,
                    )
                declarations.assert_called_once()
                for request in requests:
                    self.assertEqual([tool["function"]["name"] for tool in request["tools"]],
                                     ["inspect"])
                    self.assertEqual(request["tools"][0]["function"]["description"], label)
                observation = json.loads(requests[1]["messages"][-1]["content"])
                self.assertEqual(observation, {"success": True, "result": {"source": label}})
                self.assertEqual(result.termination_reason, "completed")

    def test_tool_registered_elsewhere_is_not_available(self) -> None:
        other = ToolRegistry()
        handler = Mock(return_value={"value": "unexpected"})
        other.register(name="outside", description="Outside tool",
                       arguments_model=ToolArguments)(handler)
        model = Mock()
        model.generate.side_effect = [completion("outside"), completion()]
        result = run_agent(
            limits=RunLimits(),
            user_input="Run a tool.", model=model, context=self.context,
            system_prompt="Answer questions.", tool_registry=ToolRegistry(),
        )
        handler.assert_not_called()
        self.assertEqual(json.loads(result.messages[-2]["content"])["error"]["code"],
                         "unknown_tool")

    def test_invalid_prompt_fails_before_declarations_events_or_requests(self) -> None:
        for prompt in ["", " \n", None, False, 1, []]:
            with self.subTest(prompt=prompt):
                model, registry = Mock(), Mock(spec=ToolRegistry)
                events = []
                with self.assertRaisesRegex(ValueError, "system_prompt"):
                    run_agent(
                        limits=RunLimits(),
                        user_input="Inspect.", model=model, context=self.context,
                        system_prompt=prompt, tool_registry=registry, on_event=events.append,
                    )
                model.generate.assert_not_called()
                registry.api_tools.assert_not_called()
                self.assertEqual(events, [])
