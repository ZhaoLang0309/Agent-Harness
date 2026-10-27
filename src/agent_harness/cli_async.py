"""Async CLI resource ownership; core orchestration stays in run_agent_async."""

import argparse
import asyncio
import signal
import sys
from contextlib import AsyncExitStack
from threading import Event
from types import FrameType

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.async_support import await_cleanup
from agent_harness.cli_output import format_run_summary, print_event, run_exit_code
from agent_harness.cli_session import ConversationSession
from agent_harness.cli_permission import ConsolePermissionPolicy
from agent_harness.config import RunLimits
from agent_harness.event import AgentEvent, AgentEventHandler
from agent_harness.mcp_client import connect_mcp, load_mcp_config
from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
from agent_harness.providers.base import AsyncChatModel
from agent_harness.run_state import AgentRun
from agent_harness.tool_registry import ToolContext, ToolRegistry, discover_tools, registry
from agent_harness.trace import JsonlTraceWriter
from agent_harness.tool_recovery import ToolRecoveryPolicy
from agent_harness.stream_types import ModelTextDelta


async def _run_turn(
    *, args: argparse.Namespace, model: AsyncChatModel, context: ToolContext,
    tools: ToolRegistry, limits: RunLimits, writer: AgentEventHandler | None,
    previous_run: AgentRun | None = None,
) -> AgentRun:
    cancel_event = Event()
    current = asyncio.current_task()
    assert current is not None
    prior_handler = signal.getsignal(signal.SIGINT)
    printed = False

    def interrupt(signum: int, frame: FrameType | None) -> None:
        if cancel_event.is_set():
            current.cancel()
        else:
            cancel_event.set()

    def observe(event: AgentEvent) -> None:
        if writer is not None:
            writer(event)
        print_event(event)

    def display(delta: ModelTextDelta) -> None:
        nonlocal printed
        printed = True
        print(delta.text, end="", flush=True)

    signal.signal(signal.SIGINT, interrupt)
    try:
        result = await run_agent_async(
            user_input=args.prompt, model=model, context=context, system_prompt=args.system_prompt,
            tool_registry=tools, limits=limits, on_event=observe, previous_run=previous_run,
            cancel_event=cancel_event, permission_policy=ConsolePermissionPolicy(mode=args.approval_mode),
            stream=args.stream, on_text_delta=display if args.stream else None,
            tool_recovery_policy=(
                ToolRecoveryPolicy(max_recoveries=args.max_tool_recoveries)
                if args.max_tool_recoveries is not None else None
            ),
        )
    finally:
        signal.signal(signal.SIGINT, prior_handler)
        if printed:
            print(flush=True)
    if not printed and result.answer is not None:
        print(result.answer)
    print(format_run_summary(result), file=sys.stderr)
    return result


async def _chat(
    *, args: argparse.Namespace, model: AsyncChatModel, context: ToolContext,
    tools: ToolRegistry, limits: RunLimits, writer: AgentEventHandler | None,
) -> int:
    session = ConversationSession(
        system_prompt=args.system_prompt,
        path=args.session_file.expanduser() if args.session_file is not None else None,
    )
    while True:
        # No work is running while waiting for the next turn. Permission prompts
        # during a run use the existing cancellable worker-thread policy.
        try:
            prompt = input("You> ")
        except EOFError:
            return 0
        if not prompt.strip():
            continue
        if prompt.strip() == "/exit":
            return 0
        if prompt.strip() == "/reset":
            session.reset()
            continue
        turn_args = argparse.Namespace(**vars(args))
        turn_args.prompt = prompt
        result = await _run_turn(args=turn_args, model=model, context=context, tools=tools,
                                 limits=limits, writer=writer, previous_run=session.previous_run)
        session.accept(result)


async def run_async_cli(*, args: argparse.Namespace, context: ToolContext, limits: RunLimits) -> int:
    config = load_mcp_config(args.mcp_config) if args.mcp_config is not None else None
    discover_tools()
    tools: ToolRegistry = registry
    async with AsyncExitStack() as stack:
        writer = None
        if args.trace_file is not None:
            writer = JsonlTraceWriter(args.trace_file.expanduser())
            stack.callback(writer.close)
        if config is not None:
            tools = await stack.enter_async_context(connect_mcp(config, base_registry=tools))
        if args.tools is not None:
            tools = tools.select(args.tools)
        model = AsyncDeepSeekModel()
        stack.push_async_callback(await_cleanup, model.aclose)
        if args.command == "chat":
            return await _chat(args=args, model=model, context=context, tools=tools,
                               limits=limits, writer=writer)
        result = await _run_turn(args=args, model=model, context=context, tools=tools,
                                 limits=limits, writer=writer)
        return run_exit_code(result)
