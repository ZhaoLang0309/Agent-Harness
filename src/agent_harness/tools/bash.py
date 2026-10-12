import subprocess

from pydantic import Field

from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import (
    ToolArguments,
    ToolContext,
    registry
)
from agent_harness.validation import NonblankString


MAX_OUTPUT_CHARS = 20_000


class BashArguments(ToolArguments):
    command: NonblankString = Field(description="The Bash command to execute.")
    timeout_seconds: int = Field(default=30, ge=1, le=120, description="Execution timeout in seconds.")


@registry.register(
    name="bash",
    description=(
        "Execute a Bash command in the workspace. "
        "Use it for terminal commands, pipelines, and running tests. "
        "Each call starts a new shell; directory changes do not persist."
    ),
    arguments_model=BashArguments,
)
def bash(
    context: ToolContext,
    arguments: BashArguments,
) -> ToolOutput:
    completed = subprocess.run(
        ["/bin/bash", "-c", arguments.command],
        cwd=context.workspace,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=arguments.timeout_seconds,
        check=False,
    )

    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout[:MAX_OUTPUT_CHARS],
        "stderr": completed.stderr[:MAX_OUTPUT_CHARS],
        "stdout_truncated": len(completed.stdout) > MAX_OUTPUT_CHARS,
        "stderr_truncated": len(completed.stderr) > MAX_OUTPUT_CHARS,
    }
