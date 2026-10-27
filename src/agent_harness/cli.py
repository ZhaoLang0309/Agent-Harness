"""Assemble CLI resources, handle interrupts, and run commands or chat turns."""

import signal
import asyncio
import sys
from contextlib import ExitStack
from pathlib import Path
from threading import Event
from types import FrameType

from dotenv import load_dotenv
from openai import APIError

from agent_harness.agent_loop import run_agent
from agent_harness.cli_args import SYSTEM_PROMPT, parse_args
from agent_harness.config import RunLimits
from agent_harness.event import AgentEvent, AgentEventHandler
from agent_harness.providers.base import ChatModel, ModelError
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.retry import RetryPolicy
from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session
from agent_harness.tool_registry import ToolContext, ToolRegistry, discover_tools, registry
from agent_harness.trace import JsonlTraceWriter, serialize_agent_event
from agent_harness.cli_permission import ApprovalMode, ConsolePermissionPolicy
from agent_harness.compaction import CompactionPolicy
from agent_harness.instructions import load_instructions
from agent_harness.tool_recovery import ToolRecoveryPolicy


def _format_run_summary(result: AgentRun) -> str:
    usage = result.usage
    summary = (
        f"Termination: {result.termination_reason}; "
        f"model calls: {result.model_calls}; "
        f"tool calls: {result.tool_calls}; "
    )
    if usage is None:
        return summary + "token usage: unavailable."
    return (
        summary
        + f"reported tokens: prompt={usage.prompt_tokens}, "
        f"completion={usage.completion_tokens}, total={usage.total_tokens}; "
        f"usage coverage: {usage.reported_calls}/{usage.reported_calls + usage.missing_calls}"
    )


def _print_result(result: AgentRun) -> None:
    if result.answer is not None:
        print(result.answer)
    print(_format_run_summary(result=result), file=sys.stderr)


def print_event(event: AgentEvent) -> None:
    line = serialize_agent_event(event=event)
    print(
        line,
        file=sys.stderr,
        flush=True
    )


def run_interactive(
    *,
    model: ChatModel,
    context: ToolContext,
    system_prompt: str,
    tool_registry: ToolRegistry,
    limits: RunLimits,
    session_path: Path | None = None,
    events_sink: AgentEventHandler | None = None,
    approval_mode: ApprovalMode = "ask",
    tool_recovery_policy: ToolRecoveryPolicy | None = None,
) -> int:
    previous_run: AgentRun | None = None
    if session_path:
        try:
            previous_run = load_session(path=session_path)
        except FileNotFoundError:
            pass
        else:
            if previous_run.messages[0]["content"] != system_prompt:
                raise ValueError("Session system_prompt dose not match.")
            print("Session loaded.", file=sys.stderr)

    while True:
        try:
            user_input = input("You> ")
        except EOFError:
            return 0
        if not user_input.strip():
            continue
        if user_input.strip() == "/exit":
            return 0
        if user_input.strip() == "/reset":
            if session_path is not None:
                session_path.unlink(missing_ok=True)
            previous_run = None
            print("Conversation reset.", file=sys.stderr)
            continue
        result = run_cli_turn(
            user_input=user_input,
            model=model,
            context=context,
            system_prompt=system_prompt,
            tool_registry=tool_registry,
            limits=limits,
            previous_run=previous_run,
            events_sink=events_sink,
            approval_mode=approval_mode,
            tool_recovery_policy=tool_recovery_policy,
        )
        _print_result(result)

        if result.termination_reason == "completed":
            if session_path is not None:
                save_session(path=session_path, run=result)
            previous_run = result

def run_cli_turn(
    *,
    user_input: str,
    model: ChatModel,
    context: ToolContext,
    system_prompt: str,
    tool_registry: ToolRegistry,
    limits: RunLimits,
    previous_run: AgentRun | None = None,
    events_sink: AgentEventHandler | None = None,
    approval_mode: ApprovalMode = "ask",
    tool_recovery_policy: ToolRecoveryPolicy | None = None,
) -> AgentRun:
    interrupt_requested = False
    notice_printed = False

    class InterruptEvent(Event):
        def is_set(self) -> bool:
            return interrupt_requested or super().is_set()

    cancel_event = InterruptEvent()
    previous_handler = signal.getsignal(signal.SIGINT)

    def handle_interrupt(
            signum: int,
            frame: FrameType | None
    ) -> None:
        nonlocal interrupt_requested
        if interrupt_requested:
            raise KeyboardInterrupt

        interrupt_requested = True

    def observe(event: AgentEvent) -> None:
        nonlocal notice_printed
        if cancel_event.is_set() and not notice_printed:
            notice_printed = True
            print(
                "Cancellation requested. Waiting for the current call to finish.",
                file=sys.stderr,
                flush=True
            )
        if events_sink is not None:
            events_sink(event)
        print_event(event)
    signal.signal(signal.SIGINT, handle_interrupt)
    try:
        return run_agent(
            user_input=user_input,
            model=model,
            context=context,
            system_prompt=system_prompt,
            tool_registry=tool_registry,
            limits=limits,
            on_event=observe,
            previous_run=previous_run,
            cancel_event=cancel_event,
            permission_policy=ConsolePermissionPolicy(mode=approval_mode),
            tool_recovery_policy=tool_recovery_policy,
        )
    finally:
        signal.signal(signal.SIGINT, previous_handler)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_dotenv(dotenv_path=Path.cwd() / ".env")

    try:
        limits = RunLimits(
            max_steps=args.max_steps,
            max_tool_calls=args.max_tool_calls,
            max_history_turns=args.max_history_turns,
            retry=RetryPolicy(
                max_retries=args.max_model_retries,
                base_delay_seconds=args.retry_base_delay,
                max_delay_seconds=args.retry_max_delay,
            ),
            max_input_tokens=args.max_input_tokens,
            compaction=CompactionPolicy(
                mode=args.context_compaction,
                keep_recent_completed_turns=args.keep_recent_completed_turns
            )
        )
        context = ToolContext(workspace=args.workspace.expanduser())
        tool_recovery_policy = (
            ToolRecoveryPolicy(max_recoveries=args.max_tool_recoveries)
            if args.max_tool_recoveries is not None else None
        )
        args.system_prompt = load_instructions(
            workspace=context.workspace, base_prompt=args.system_prompt, paths=args.instruction_files,
        )
        if (
            args.command == "chat"
            and args.trace_file is not None
            and args.session_file is not None
            and args.trace_file.expanduser().resolve() == args.session_file.expanduser().resolve()
        ):
            raise ValueError("Trace file and session file must use different paths.")

        if args.async_mode or args.stream or args.mcp_config is not None:
            from agent_harness.cli_async import run_async_cli
            return asyncio.run(run_async_cli(args=args, context=context, limits=limits))

        # Register in creation order so the model closes before the trace writer.
        with ExitStack() as stack:
            writer: JsonlTraceWriter | None = None
            if args.trace_file:
                writer = JsonlTraceWriter(args.trace_file.expanduser())
                stack.callback(writer.close)
            model = DeepSeekModel()
            stack.callback(model.close)
            discover_tools()
            selected_registry = registry if args.tools is None else registry.select(args.tools)
            if args.command == "chat":
                return run_interactive(
                    model=model,
                    context=context,
                    system_prompt=args.system_prompt,
                    tool_registry=selected_registry,
                    limits=limits,
                    session_path=(
                        args.session_file.expanduser() if args.session_file is not None else None
                    ),
                    events_sink=writer,
                    approval_mode=args.approval_mode,
                    tool_recovery_policy=tool_recovery_policy,
                )
            result = run_cli_turn(
                user_input=args.prompt,
                model=model,
                context=context,
                system_prompt=args.system_prompt,
                tool_registry=selected_registry,
                limits=limits,
                events_sink=writer,
                approval_mode=args.approval_mode,
                tool_recovery_policy=tool_recovery_policy,
            )
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("Interrupted.", file=sys.stderr)
        return 130
    except (APIError, OSError, ValueError, ModelError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    _print_result(result)
    if result.termination_reason == "completed":
        return 0
    if result.termination_reason == "cancelled":
        return 130
    return 2
if __name__ == "__main__":
    raise SystemExit(main())
