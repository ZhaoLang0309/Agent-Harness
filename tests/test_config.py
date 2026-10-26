import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from pydantic import ValidationError

from agent_harness import cli
from agent_harness.agent_loop import AgentRun
from agent_harness.config import RunLimits


class RunLimitsTests(unittest.TestCase):
    def test_defaults_and_custom_limits(self) -> None:
        self.assertEqual(RunLimits().model_dump(), {
            "max_steps": 10, "max_tool_calls": 20, "max_history_turns": None,
            "max_input_tokens": None,
            "compaction": {"mode": "off", "keep_recent_completed_turns": 1},
            "retry": {"max_retries": 0, "base_delay_seconds": 0.5, "max_delay_seconds": 8.0},
        })
        limits = RunLimits(max_steps=2, max_tool_calls=3, max_history_turns=1)
        self.assertEqual(limits.model_dump(), {
            "max_steps": 2, "max_tool_calls": 3, "max_history_turns": 1,
            "max_input_tokens": None,
            "compaction": {"mode": "off", "keep_recent_completed_turns": 1},
            "retry": {"max_retries": 0, "base_delay_seconds": 0.5, "max_delay_seconds": 8.0},
        })

    def test_all_integer_fields_reject_coercion_and_nonpositive_values(self) -> None:
        for name in ["max_steps", "max_tool_calls", "max_history_turns", "max_input_tokens"]:
            for value in [True, False, "3", 3.0, 1.5, 0, -1, [], {}]:
                with self.subTest(name=name, value=value), self.assertRaises(ValidationError):
                    RunLimits(**{name: value})

    def test_none_is_allowed_only_for_history_limit(self) -> None:
        self.assertIsNone(RunLimits(max_history_turns=None).max_history_turns)
        for name in ["max_steps", "max_tool_calls"]:
            with self.subTest(name=name), self.assertRaises(ValidationError):
                RunLimits(**{name: None})

    def test_unknown_fields_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            RunLimits(max_step=3)

    def test_configuration_is_immutable(self) -> None:
        limits = RunLimits()
        with self.assertRaises(ValidationError):
            limits.max_steps = 2
        self.assertEqual(limits.max_steps, 10)

    def test_cli_validates_configuration_before_constructing_client(self) -> None:
        with TemporaryDirectory() as directory:
            args = cli.parse_args(["run", "Task", "--workspace", directory])
            args.max_tool_calls = True
            with patch.object(cli, "parse_args", return_value=args), patch.object(cli, "load_dotenv"):
                with patch.object(cli, "DeepSeekModel") as create_model:
                    with redirect_stderr(io.StringIO()) as stderr:
                        self.assertEqual(cli.main([]), 1)
            create_model.assert_not_called()
            self.assertIn("max_tool_calls", stderr.getvalue())

    def test_interactive_turns_reuse_the_same_validated_configuration(self) -> None:
        limits = RunLimits(max_steps=2, max_tool_calls=3, max_history_turns=1)
        with TemporaryDirectory() as directory:
            result = AgentRun("Done", "completed", 1, [])
            with patch.object(cli, "run_agent", return_value=result) as run:
                with patch("builtins.input", side_effect=["First task", "Second task", "/exit"]):
                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                        code = cli.run_interactive(
                            model=Mock(), context=cli.ToolContext(workspace=Path(directory)),
                            system_prompt=cli.SYSTEM_PROMPT, tool_registry=cli.registry,
                            limits=limits,
                        )
            self.assertEqual(code, 0)
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertIs(call.kwargs["limits"], limits)
