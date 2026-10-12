import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from copy import deepcopy

from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
)

from agent_harness.config import RunLimits
from agent_harness.agent_loop import run_agent
from agent_harness.tool_registry import ToolContext, registry, discover_tools


def setUpModule() -> None:
    discover_tools()


class AgentLoopTests(unittest.TestCase):

    def test_does_not_execute_truncated_tool_call(self) -> None:
        response = ChatCompletion(
            id="truncated_completion",
            object="chat.completion",
            created=0,
            model="fake-model",
            choices=[
                {
                    "index": 0,
                    "finish_reason": "length",
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_truncated",
                                "type": "function",
                                "function": {
                                    "name": "bash",
                                    "arguments": '{"command":"printf hello"}',
                                },
                            }
                        ],
                    },
                }
            ],
        )
        model = Mock()
        model.generate.return_value = response

        with TemporaryDirectory() as directory:
            with patch("agent_harness.agent_loop.execute_tool_call") as execute:
                result = run_agent(
                    limits=RunLimits(max_steps=3),
                    system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Inspect the workspace.",
                    model=model,
                    context=ToolContext(workspace=Path(directory)),
                )
                execute.assert_not_called()

        self.assertEqual(result.termination_reason, "model_incomplete")
        self.assertIsNone(result.answer)
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(
            [message["role"] for message in result.messages],
            ["system", "user", "assistant"],
        )
        self.assertEqual(
            result.messages[-1]["tool_calls"],
            [{
                "id": "call_truncated",
                "type": "function",
                "function": {
                    "name": "bash",
                    "arguments": '{"command":"printf hello"}',
                },
            }],
        )
        model.generate.assert_called_once()

    def test_returns_final_answer(self) -> None:
        response = ChatCompletion(
            id="test_completion",
            object="chat.completion",
            created=0,
            model="fake-model",
            choices=[
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": "No files need inspection.",
                    },
                }
            ],
        )
        model = Mock()
        model.generate.return_value = response

        with TemporaryDirectory() as directory:
            result = run_agent(
                limits=RunLimits(max_steps=3),
                system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Describe your capabilities.",
                model=model,
                context=ToolContext(workspace=Path(directory)),
            )

        self.assertEqual(result.answer, "No files need inspection.")
        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(
            [message["role"] for message in result.messages],
            ["system", "user", "assistant"],
        )
        model.generate.assert_called_once()

    def test_executes_tool_on_last_allowed_step(self) -> None:
        response = ChatCompletion(
            id="test_completion",
            object="chat.completion",
            created=0,
            model="fake-model",
            choices=[
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_001",
                                "type": "function",
                                "function": {
                                     "name": "bash",
                                     "arguments": json.dumps({"command":"printf hello"})
                                },
                            },
                        ],
                    },
                },
            ],
        )
        model = Mock()
        model.generate.return_value = response

        with TemporaryDirectory() as directory:
            result = run_agent(
                limits=RunLimits(max_steps=1),
                system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Describe your capabilities.",
                model=model,
                context=ToolContext(workspace=Path(directory)),
            )

        self.assertEqual(result.termination_reason, "max_steps_exceeded")
        self.assertIs(result.answer, None)
        self.assertEqual(result.model_calls, 1)
        self.assertEqual(
            [message["role"] for message in result.messages],
            ["system", "user", "assistant", "tool"],
        )
        self.assertEqual(result.messages[-1]["tool_call_id"], "call_001")
        content = json.loads(result.messages[-1]["content"])
        self.assertTrue(content["success"])
        self.assertEqual(content["result"]["stdout"], "hello")
        model.generate.assert_called_once()

    def test_completes_after_tool_result(self) -> None:
        tool_response = ChatCompletion(
            id="tool_id",
            object="chat.completion",
            created=0,
            model="fake-model",
            choices=[
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_001",
                                "type": "function",
                                "function": {
                                    "name": "bash",
                                    "arguments": json.dumps({"command": "printf hello"})
                                }
                            }
                        ]
                    }
                }
            ]
        )

        final_response = ChatCompletion(
            id="final_id",
            object="chat.completion",
            created=1,
            model="fake-model",
            choices=[
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": "The command printed hello."
                    }
                }
            ]
        )

        requested_histories: list[list[ChatCompletionMessageParam]] = []
        responses = iter([tool_response, final_response])

        def fake_generate(
                    messages: list[ChatCompletionMessageParam],
                    *,
                    tools: list[ChatCompletionToolParam] | None = None,
        ) -> ChatCompletion:
            requested_histories.append(deepcopy(messages))
            return next(responses)

        model = Mock()
        model.generate.side_effect = fake_generate

        with TemporaryDirectory() as directory:
            result = run_agent(
                limits=RunLimits(max_steps=2),
                system_prompt="You are a helpful assistant.", tool_registry=registry, user_input="Describe your capabilities.",
                model=model,
                context=ToolContext(workspace=Path(directory)),
            )

        self.assertEqual(result.termination_reason, "completed")
        self.assertEqual(result.answer, "The command printed hello.")
        self.assertEqual(result.model_calls, 2)
        self.assertEqual(model.generate.call_count, 2)
        self.assertEqual(
            [message["role"] for message in result.messages],
            ["system", "user", "assistant", "tool", "assistant"],
        )
        self.assertEqual(result.messages[-2]["tool_call_id"], "call_001")
        content = json.loads(result.messages[-2]["content"])
        self.assertTrue(content["success"])
        self.assertEqual(content["result"]["stdout"], "hello")

        self.assertEqual(
            [message["role"] for message in requested_histories[0]],
            ["system", "user"],
        )
        self.assertEqual(
            [message["role"] for message in requested_histories[1]],
            ["system", "user", "assistant", "tool"],
        )
        self.assertEqual(requested_histories[1][-1]["tool_call_id"], "call_001")
        content = json.loads(requested_histories[1][-1]["content"])
        self.assertTrue(content["success"])
        self.assertEqual(content["result"]["stdout"], "hello")



if __name__ == "__main__":
    unittest.main()
