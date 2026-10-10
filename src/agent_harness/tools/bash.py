import subprocess

from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import (
    ToolContext,
    registry
)

MAX_OUTPUT_CHARS = 20_000

@registry.register(
    name="bash",
    description=(
        "Execute a Bash command in the workspace. "
        "Use it for terminal commands, pipelines, and running tests. "
        "Each call starts a new shell; directory changes do not persist."
    ),
    parameters={
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The Bash command to execute.",
            },
            "timeout_seconds": {
                "type": "integer",
                "minimum": 1,
                "maximum": 120,
                "description": "Execution timeout. Defaults to 30 seconds.",
            }
        },
        "required": ["command"],
        "additionalProperties": False,
    },
)
def bash(
    context: ToolContext,
    command: str,
    timeout_seconds: int = 30,
) -> ToolOutput:
    if not isinstance(command, str) or not command.strip():
        raise ValueError("command must be a non-empty string.")

    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 120:
        raise ValueError("timeout_seconds must be an integer from 1 to 120.")

    completed = subprocess.run(
        ["/bin/bash", "-c", command],
        cwd=context.workspace,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
    )

    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout[:MAX_OUTPUT_CHARS],
        "stderr": completed.stderr[:MAX_OUTPUT_CHARS],
        "stdout_truncated": len(completed.stdout) > MAX_OUTPUT_CHARS,
        "stderr_truncated": len(completed.stderr) > MAX_OUTPUT_CHARS,
    }

    