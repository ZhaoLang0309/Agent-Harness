import json
import unittest
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_harness import agent_loop
from agent_harness.error import WorkspaceConflictError
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolDefinition, discover_tools, registry


def setUpModule() -> None:
    discover_tools()


class ToolFailureClassificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.context = ToolContext(workspace=self.workspace)

    def test_expected_failures_keep_distinct_codes_and_call_ids(self) -> None:
        cases = [
            (WorkspaceConflictError("Read again"), "file_changed"),
            (FileNotFoundError("Missing file"), "file_not_found"),
            (PermissionError("Access denied"), "permission_denied"),
            (OSError("Disk error"), "execution_failed"),
            (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid"), "execution_failed"),
            (ValueError("Invalid argument"), "invalid_arguments"),
            (TimeoutExpired("test", 1), "tool_timeout"),
        ]
        for error, expected_code in cases:
            with self.subTest(error=type(error).__name__):
                calls = []

                def handler(context, arguments):
                    calls.append(context)
                    raise error

                definition = ToolDefinition("test", "Test tool", ToolArguments, handler)
                with patch.object(registry, "get", return_value=definition):
                    message = agent_loop.execute_tool_call(
                        tool_registry=registry, call_id="call_failure", name="test", arguments_json="{}",
                        context=self.context,
                    )
                self.assertEqual(message["role"], "tool")
                self.assertEqual(message["tool_call_id"], "call_failure")
                payload = json.loads(message["content"])
                self.assertFalse(payload["success"])
                self.assertEqual(payload["error"]["code"], expected_code)
                if not isinstance(error, TimeoutExpired):
                    self.assertEqual(payload["error"]["message"], str(error))
                self.assertEqual(calls, [self.context])

    def test_missing_read_file_returns_file_not_found(self) -> None:
        discover_tools()
        message = agent_loop.execute_tool_call(
            tool_registry=registry, call_id="read_missing", name="read",
            arguments_json='{"path":"missing.txt"}', context=self.context,
        )
        payload = json.loads(message["content"])
        self.assertFalse(payload["success"])
        self.assertEqual(payload["error"]["code"], "file_not_found")
        self.assertFalse((self.workspace / "missing.txt").exists())

    def test_unexpected_handler_typeerror_propagates(self) -> None:
        def handler(context, arguments):
            raise TypeError("Programming error")

        definition = ToolDefinition("test", "Test tool", ToolArguments, handler)
        with patch.object(registry, "get", return_value=definition):
            with self.assertRaisesRegex(TypeError, "Programming error"):
                agent_loop.execute_tool_call(
                    tool_registry=registry, call_id="call_bug", name="test", arguments_json="{}",
                    context=self.context,
                )


if __name__ == "__main__":
    unittest.main()
