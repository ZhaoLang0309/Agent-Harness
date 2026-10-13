import os
import subprocess
import signal
import time

from pydantic import Field

from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import (
    ToolArguments,
    ToolContext,
    registry
)
from agent_harness.validation import NonblankString


MAX_OUTPUT_CHARS = 20_000
POLL_INTERVAL_SECONDS = 0.1
TERMINATION_GRACE_SECONDS = 1.0


class BashArguments(ToolArguments):
    command: NonblankString = Field(description="The Bash command to execute.")
    timeout_seconds: int = Field(default=30, ge=1, le=120, description="Execution timeout in seconds.")

def _stop_process_group(process: subprocess.Popen[str]) -> tuple[str, str]:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass

    try:
        return process.communicate(timeout=TERMINATION_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return process.communicate()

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
    command = ["/bin/bash", "-c", arguments.command]

    process = subprocess.Popen(
        command,
        cwd=context.workspace,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True
    )

    reason = "completed"
    stdout = ""
    stderr = ""

    try:
        deadline = time.monotonic() + arguments.timeout_seconds
        while True:
            if context.cancel_event and context.cancel_event.is_set():
                reason = "cancelled"
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reason = "timeout"
                break
            try:
                stdout, stderr = process.communicate(
                    timeout=min(POLL_INTERVAL_SECONDS, remaining)
                )
                break
            except subprocess.TimeoutExpired:
                continue

    except BaseException:
        _stop_process_group(process)
        raise

    if reason != "completed":
        stdout, stderr = _stop_process_group(process=process)

    if reason == "timeout":
        raise subprocess.TimeoutExpired(
            cmd=command,
            timeout=arguments.timeout_seconds
        )


    return {
        "exit_code": process.returncode,
        "stdout": stdout[:MAX_OUTPUT_CHARS],
        "stderr": stderr[:MAX_OUTPUT_CHARS],
        "stdout_truncated": len(stdout) > MAX_OUTPUT_CHARS,
        "stderr_truncated": len(stderr) > MAX_OUTPUT_CHARS,
        "cancelled": reason == "cancelled"
    }
