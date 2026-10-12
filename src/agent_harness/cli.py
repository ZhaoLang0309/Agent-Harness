import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError

from agent_harness.agent_loop import run_agent, AgentRun
from agent_harness.config import RunLimits
from agent_harness.validation import require_nonblank_string, require_positive_integer
from agent_harness.event import AgentEvent
from agent_harness.providers.base import ChatModel
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.tool_registry import ToolContext, discover_tools, registry, ToolRegistry
from agent_harness.session import load_session, save_session

SYSTEM_PROMPT = (
    "You are a helpful assistant. "
    "Use the available tools when needed to complete the user's request."
)

def print_event(event: AgentEvent) -> None:
    print(
        json.dumps(
            asdict(event),
            ensure_ascii=False,
            allow_nan=False
        ),
        file=sys.stderr,
        flush=True
    )

def positive_integer(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "Must be a positive integer."
        ) from error

    try:
        return require_positive_integer(number, name="Value")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Must be a positive integer.") from error

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    defaults = RunLimits()
    parser = argparse.ArgumentParser(
        description="Run an AI agent in a local workspace"
    )

    common_parser = argparse.ArgumentParser(add_help=False)

    common_parser.add_argument(
        "--max-history-turns",
        type=positive_integer,
        default=defaults.max_history_turns,
        help="Maximum conversation turns in context, including the current turn."
    )

    common_parser.add_argument(
        "--system-prompt",
        type=str,
        default=SYSTEM_PROMPT
    )

    common_parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory. Default to the current directory."
    )
    
    common_parser.add_argument(
        "--max-steps",
        type=positive_integer,
        default=defaults.max_steps,
        help=f"Maximum model calls. Default to {defaults.max_steps}."
    )
    
    common_parser.add_argument(
        "--max-tool-calls",
        type=positive_integer,
        default=defaults.max_tool_calls,
        help=f"Maximum tool calls. Default to {defaults.max_tool_calls}."
    )

    common_parser.add_argument(
        "--tools",
        nargs="*",
        default=None,
        metavar="NAME",
        help="Expose only the named tools. Supply no names to disable tools."
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True
    )

    run_parser = subparsers.add_parser(
        "run",
        parents=[common_parser]
    )

    chat_parser = subparsers.add_parser(
        "chat",
        parents=[common_parser]
    )

    run_parser.add_argument(
        "prompt",
        type=str
    )

    chat_parser.add_argument(
        "--session-file",
        type=Path,
        default=None,
        help="Load and save an interactive session."
    )

    args = parser.parse_args(argv)
    try:
        args.system_prompt = require_nonblank_string(args.system_prompt, name="System prompt")
        if args.command == "run":
            args.prompt = require_nonblank_string(args.prompt, name="Prompt")
    except ValueError as error:
        parser.error(str(error))
    

    return args

def run_interactive(
        *,
        model: ChatModel,
        context: ToolContext,
        system_prompt: str,
        tool_registry: ToolRegistry,
        limits: RunLimits,
        session_path: Path | None = None,
) -> int:
    previous_run: AgentRun | None = None
    if session_path:
        try:
            previous_run = load_session(path=session_path)
        except FileNotFoundError as error:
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
        result = run_agent(
            user_input=user_input,
            model=model,
            context=context,
            system_prompt=system_prompt,
            tool_registry=tool_registry,
            limits=limits,
            on_event=print_event,
            previous_run=previous_run,
        )
        if result.answer is not None:
            print(result.answer)
        print(
            f"Termination: {result.termination_reason}; "
            f"model calls: {result.model_calls}; "
            f"tool calls: {result.tool_calls}",
            file=sys.stderr
        )
        if result.termination_reason == "completed":
            if session_path is not None:
                save_session(path=session_path, run=result)
            previous_run = result
            

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_dotenv(dotenv_path=Path.cwd() / ".env")

    try:
        limits = RunLimits(
            max_steps=args.max_steps,
            max_tool_calls=args.max_tool_calls,
            max_history_turns=args.max_history_turns,
        )
        context = ToolContext(workspace=args.workspace.expanduser())
        model = DeepSeekModel()

        try:
            discover_tools()
            selected_registry = (
                registry
                if args.tools is None
                else registry.select(args.tools)
            )
            if args.command == "chat":
                return run_interactive(
                    model=model,
                    context=context,
                    system_prompt=args.system_prompt,
                    tool_registry=selected_registry,
                    limits=limits,
                    session_path=(
                        args.session_file.expanduser()
                        if args.session_file is not None
                        else None
                    ),
                )
            result = run_agent(
                user_input=args.prompt,
                model=model,
                context=context,
                system_prompt=args.system_prompt,
                tool_registry=selected_registry,
                limits=limits,
                on_event=print_event,
            )
        finally:
            model.close()
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except(APIError, OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if result.answer is not None:
        print(result.answer)

    print(
        f"Termination: {result.termination_reason}; "
        f"model calls: {result.model_calls}; "
        f"tool calls: {result.tool_calls}",
        file=sys.stderr
    )

    return 0 if result.termination_reason == "completed" else 2

if __name__ == "__main__":
    raise SystemExit(main())
