import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from agent_harness import cli
from agent_harness.agent_loop import AgentRun


class CLICommandTests(unittest.TestCase):
    def test_shared_options_are_available_on_both_commands(self) -> None:
        for command in ["run", "chat"]:
            with self.subTest(command=command):
                argv = [command] + (["Hello"] if command == "run" else [])
                args = cli.parse_args(argv + [
                    "--workspace", "/tmp", "--max-steps", "2", "--max-tool-calls", "3",
                    "--system-prompt", "Explain clearly.",
                ])
                self.assertEqual(args.command, command)
                self.assertEqual(args.workspace, Path("/tmp"))
                self.assertEqual((args.max_steps, args.max_tool_calls), (2, 3))
                self.assertEqual(args.system_prompt, "Explain clearly.")
                self.assertFalse(hasattr(args, "session_file" if command == "run" else "prompt"))

    def test_invalid_combinations_and_blank_system_prompts_exit_two(self) -> None:
        cases = [[], ["run"], ["run", " "], ["chat", "Hello"],
                 ["run", "Hello", "--session-file", "session.json"],
                 ["--interactive"], ["Hello"],
                 ["run", "Hello", "--system-prompt", " "],
                 ["chat", "--system-prompt", ""]]
        for argv in cases:
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.parse_args(argv)
                self.assertEqual(raised.exception.code, 2)

    def test_custom_system_prompt_reaches_both_runtime_entries(self) -> None:
        with TemporaryDirectory() as directory:
            for command in ["run", "chat"]:
                with self.subTest(command=command):
                    model = Mock()
                    argv = [command] + (["Hello"] if command == "run" else [])
                    argv += ["--workspace", directory, "--system-prompt", "Explain clearly."]
                    with patch.object(cli, "load_dotenv"), patch.object(cli, "discover_tools"):
                        with patch.object(cli, "DeepSeekModel", return_value=model):
                            with patch.object(cli, "run_cli_turn", return_value=AgentRun("Done", "completed", 1, [])) as run:
                                with patch.object(cli, "run_interactive", return_value=0) as chat:
                                    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                                        self.assertEqual(cli.main(argv), 0)
                    entry = run if command == "run" else chat
                    other = chat if command == "run" else run
                    entry.assert_called_once()
                    self.assertEqual(entry.call_args.kwargs["system_prompt"], "Explain clearly.")
                    other.assert_not_called()
                    model.close.assert_called_once()
