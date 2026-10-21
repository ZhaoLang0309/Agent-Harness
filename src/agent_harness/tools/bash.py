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
from agent_harness.process_output import ProcessOutputCollector


MAX_OUTPUT_CHARS = 20_000
POLL_INTERVAL_SECONDS = 0.1
TERMINATION_GRACE_SECONDS = 1.0


class BashArguments(ToolArguments):
    command: NonblankString = Field(description="The Bash command to execute.")
    timeout_seconds: int = Field(default=30, ge=1, le=120, description="Execution timeout in seconds.")

def _signal_process_group(process: subprocess.Popen[bytes], sig: int) -> None:
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        pass

def _stop_process_group(
    process: subprocess.Popen[bytes],
    *,
    output: ProcessOutputCollector
) -> None:
    _signal_process_group(process=process, sig=signal.SIGTERM)
    deadline = time.monotonic() + TERMINATION_GRACE_SECONDS

    while process.poll() is None or not output.finished:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _signal_process_group(process=process, sig=signal.SIGKILL)
            break
        output.drain_once(timeout=min(POLL_INTERVAL_SECONDS, remaining))

    while process.poll() is None or not output.finished:
        output.drain_once(timeout=POLL_INTERVAL_SECONDS)

    process.wait()

def _force_stop_process_group(process: subprocess.Popen[bytes]) -> None:
    _signal_process_group(process=process, sig=signal.SIGKILL)
    process.wait()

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
        bufsize=0,
        start_new_session=True
    )

    reason = "completed"
    output: ProcessOutputCollector | None = None

    try:
        deadline = time.monotonic() + arguments.timeout_seconds
        output = ProcessOutputCollector(
            process=process,
            max_chars=MAX_OUTPUT_CHARS
        )
        while True:
            if context.cancel_event and context.cancel_event.is_set():
                reason = "cancelled"
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reason = "timeout"
                break
            if process.poll() is not None and output.finished:
                break
            output.drain_once(timeout=min(POLL_INTERVAL_SECONDS, remaining))
        if reason == "completed":
            process.wait()
        else:
            _stop_process_group(process=process, output=output)

    except BaseException:
        try:
            if output is None:
                _force_stop_process_group(process=process)
            else:
                _stop_process_group(process=process, output=output)
        except BaseException:
            _force_stop_process_group(process=process)
        raise

    finally:
        if output is not None:
            output.close()
        else:
            try:
                if process.stdout is not None:
                    process.stdout.close()
            finally:
                if process.stderr is not None:
                    process.stderr.close()

    if reason == "timeout":
        raise subprocess.TimeoutExpired(
            cmd=command,
            timeout=arguments.timeout_seconds
        )


    return {
        "exit_code": process.returncode,
        "stdout": output.stdout.text,
        "stderr": output.stderr.text,
        "stdout_truncated": output.stdout.truncated,
        "stderr_truncated": output.stderr.truncated,
        "cancelled": reason == "cancelled"
    }
