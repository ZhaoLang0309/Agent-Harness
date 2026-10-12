import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openai.types.chat import ChatCompletion

from agent_harness.config import RunLimits
from agent_harness import cli
from agent_harness.agent_loop import AgentRun, run_agent
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry


def response():
    return ChatCompletion(
        id="offline", object="chat.completion", created=0, model="fake-model",
        choices=[{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant", "content": "New answer",
        }}],
    )


def previous_run():
    messages = [{"role": "system", "content": cli.SYSTEM_PROMPT}]
    for turn in range(5):
        messages.append({"role": "user", "content": f"Task {turn}"})
        messages.append({"role": "assistant", "tool_calls": [
            {"id": f"call_{turn}_{number}", "type": "function", "function": {
                "name": "read", "arguments": "{}",
            }} for number in range(2)
        ]})
        messages.extend({"role": "tool", "tool_call_id": f"call_{turn}_{number}",
                         "content": '{"success":false}'} for number in range(2))
        messages.append({"role": "assistant", "content": f"Answer {turn}"})
    return AgentRun("Answer 4", "completed", 2, messages, tool_calls=2)


class HistoryLimitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.context = ToolContext(workspace=self.directory)
        self.registry = ToolRegistry()

    def run_turn(self, limit, previous):
        model = Mock()
        model.generate.return_value = response()
        result = run_agent(
            limits=RunLimits(max_history_turns=limit),
            user_input="New task", model=model, context=self.context,
            system_prompt=cli.SYSTEM_PROMPT, tool_registry=self.registry,
             previous_run=previous,
        )
        return result

    def test_limits_include_current_turn_and_keep_complete_recent_turns(self) -> None:
        previous = previous_run()
        snapshot = deepcopy(previous)
        for limit, retained in [(None, 5), (1, 0), (2, 1), (3, 2), (6, 5), (10, 5)]:
            with self.subTest(limit=limit):
                result = self.run_turn(limit, previous)
                suffix = previous.messages[1 + (5 - retained) * 5:] if retained else []
                expected = [previous.messages[0], *suffix,
                            {"role": "user", "content": "New task"},
                            {"role": "assistant", "content": "New answer"}]
                self.assertEqual(result.messages, expected)
                self.assertEqual(sum(message["role"] == "system" for message in result.messages), 1)
                self.assertEqual((result.model_calls, result.tool_calls), (1, 0))
                self.assertEqual(previous, snapshot)

    def test_trimmed_history_is_isolated_and_can_be_saved_and_restored(self) -> None:
        previous = previous_run()
        snapshot = deepcopy(previous)
        result = self.run_turn(3, previous)
        path = self.directory / "session.json"
        save_session(path=path, run=result)
        self.assertEqual(load_session(path=path), result)
        result.messages[2]["tool_calls"][0]["function"]["arguments"] = "changed"
        self.assertEqual(previous, snapshot)

    def test_first_turn_needs_no_previous_history_for_any_limit(self) -> None:
        for limit in [None, 1, 3]:
            with self.subTest(limit=limit):
                result = self.run_turn(limit, None)
                self.assertEqual([message["role"] for message in result.messages],
                                 ["system", "user", "assistant"])

    def test_invalid_limits_fail_before_events_and_model_calls(self) -> None:
        for limit in [0, -1, True, False, 1.5, "3"]:
            with self.subTest(limit=limit):
                model, events = Mock(), []
                with self.assertRaises(ValueError):
                    run_agent(
                        limits=RunLimits(max_history_turns=limit),
                        user_input="Task", model=model, context=self.context,
                        system_prompt=cli.SYSTEM_PROMPT, tool_registry=self.registry,
                         on_event=events.append,
                    )
                model.generate.assert_not_called()
                self.assertEqual(events, [])

    def test_one_turn_limit_does_not_bypass_previous_run_checks(self) -> None:
        for change in ["unfinished", "prompt"]:
            with self.subTest(change=change):
                previous = previous_run()
                if change == "unfinished":
                    previous.termination_reason = "model_incomplete"
                else:
                    previous.messages[0]["content"] = "Different prompt"
                with self.assertRaises(ValueError):
                    self.run_turn(1, previous)

    def test_cli_parses_history_limit_on_both_commands(self) -> None:
        for command in ["run", "chat"]:
            argv = [command] + (["Task"] if command == "run" else [])
            with self.subTest(command=command):
                self.assertIsNone(cli.parse_args(argv).max_history_turns)
                self.assertEqual(cli.parse_args(argv + ["--max-history-turns", "3"]).max_history_turns, 3)
            for value in ["0", "-1", "abc"]:
                with self.subTest(command=command, value=value), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        cli.parse_args(argv + ["--max-history-turns", value])
                    self.assertEqual(raised.exception.code, 2)

    def test_cli_restored_chat_trims_before_model_request_and_saves_trimmed_history(self) -> None:
        path = self.directory / "session.json"
        previous = previous_run()
        save_session(path=path, run=previous)
        model = Mock()
        model.generate.return_value = response()
        with patch.object(cli, "DeepSeekModel", return_value=model), patch.object(cli, "load_dotenv"):
            with patch("builtins.input", side_effect=["New task", "/exit"]):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    code = cli.main(["chat", "--workspace", str(self.directory), "--session-file", str(path),
                                     "--max-history-turns", "2", "--tools"])
        self.assertEqual(code, 0)
        loaded = load_session(path=path)
        self.assertEqual([message["content"] for message in loaded.messages if message["role"] == "user"],
                         ["Task 4", "New task"])
        model.generate.assert_called_once()
        model.close.assert_called_once()
