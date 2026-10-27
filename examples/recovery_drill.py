"""Scripted offline recovery scenarios; no credentials or model service needed."""

import argparse
import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from openai.types.chat import ChatCompletion, ChatCompletionChunk

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.permissions import PermissionDecision
from agent_harness.providers.base import ModelError
from agent_harness.tool_recovery import ToolRecoveryPolicy
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.trace import JsonlTraceWriter


SCENARIOS = {
    "repair": ("completed", 1, 1),
    "exhausted": ("tool_recovery_exhausted", 0, 0),
    "denied": ("tool_recovery_stopped", 0, 0),
    "uncertain": ("tool_recovery_stopped", 1, 1),
    "replay": ("tool_recovery_stopped", 1, 1),
    "safe_failure": ("completed", 2, 0),
    "partial": ("stream_failed", 0, 0),
}


class Arguments(ToolArguments):
    value: int


def response(arguments: dict | None = None) -> ChatCompletion:
    message = {"role": "assistant", "content": "Offline task completed."}
    if arguments is not None:
        message = {"role": "assistant", "tool_calls": [{
            "id": "action", "type": "function",
            "function": {"name": "action", "arguments": json.dumps(arguments)},
        }]}
    return ChatCompletion(
        id="offline", model="scripted", object="chat.completion", created=0,
        choices=[{"index": 0, "finish_reason": "stop" if arguments is None else "tool_calls", "message": message}],
    )


class OfflineModel:
    def __init__(self, plans):
        self.plans = iter(plans)

    async def generate(self, messages, *, tools=None) -> ChatCompletion:
        return next(self.plans)

    @asynccontextmanager
    async def stream(self, messages, *, tools=None) -> AsyncGenerator[AsyncIterator[ChatCompletionChunk], None]:
        async def frames():
            yield ChatCompletionChunk(
                id="offline", model="scripted", object="chat.completion.chunk", created=0,
                choices=[{"index": 0, "delta": {"tool_calls": [{
                    "index": 0, "id": "action", "type": "function",
                    "function": {"name": "action", "arguments": '{"value":'},
                }]}}],
            )
            raise ModelError(message="Scripted stream interruption.", category="connection",
                             retryable=True, status_code=None)
        iterator = frames()
        try:
            yield iterator
        finally:
            await iterator.aclose()


async def run_scenario(scenario: str, workspace: Path, writer=None) -> dict:
    registry = ToolRegistry()
    handler_calls = 0
    events = []

    def action(context, arguments):
        nonlocal handler_calls
        handler_calls += 1
        if scenario == "safe_failure":
            if handler_calls == 1:
                raise OSError("Scripted read failure before any side effect.")
            return {"value": arguments.value}
        with (context.workspace / "effects.txt").open("a", encoding="utf-8") as stream:
            stream.write(f"{arguments.value}\n")
        if scenario == "uncertain":
            raise OSError("Scripted loss of acknowledgement after the write.")
        return {"written": True}

    registry.register(name="action", description="Offline fixture action", arguments_model=Arguments,
                      retry_safe=scenario == "safe_failure")(action)
    bad, good, final = response({"value": "invalid"}), response({"value": 2}), response()
    plans = {
        "repair": [bad, good, final], "exhausted": [bad, bad],
        "denied": [good, final], "uncertain": [good, good, final],
        "replay": [good, good, final], "safe_failure": [good, good, final], "partial": [],
    }

    def observe(event):
        events.append(event)
        if writer is not None:
            writer(event)

    result = None
    try:
        result = await run_agent_async(
            user_input="Run the offline fixture.", system_prompt="Follow the scripted offline task.",
            model=OfflineModel(plans[scenario]), tool_registry=registry, context=ToolContext(workspace),
            limits=RunLimits(), tool_recovery_policy=ToolRecoveryPolicy(max_recoveries=1),
            on_event=observe, stream=scenario == "partial",
            permission_policy=lambda request: PermissionDecision(
                allowed=scenario != "denied", reason="Scripted fixture permission.",
            ),
        )
        termination = result.termination_reason
    except ModelError:
        if scenario != "partial":
            raise
        termination = "stream_failed"
    effects = workspace / "effects.txt"
    return {
        "scenario": scenario, "termination": termination,
        "model_calls": result.model_calls if result is not None else None,
        "tool_calls": result.tool_calls if result is not None else None,
        "handler_calls": handler_calls,
        "effects": len(effects.read_text().splitlines()) if effects.exists() else 0,
        "recovery_actions": [event.action for event in events if event.kind == "tool_recovery"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="repair")
    parser.add_argument("--trace-file", type=Path)
    args = parser.parse_args(argv)
    with ExitStack() as stack:
        writer = None
        if args.trace_file is not None:
            writer = JsonlTraceWriter(args.trace_file)
            stack.callback(writer.close)
        workspace = Path(stack.enter_context(TemporaryDirectory(prefix="agent-recovery-")))
        summary = asyncio.run(run_scenario(args.scenario, workspace, writer))
    print(json.dumps(summary, ensure_ascii=False))
    observed = summary["termination"], summary["handler_calls"], summary["effects"]
    return 0 if observed == SCENARIOS[args.scenario] else 1


if __name__ == "__main__":
    raise SystemExit(main())
