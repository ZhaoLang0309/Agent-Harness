import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError

from agent_harness.agent_loop import run_agent, AgentRun
from agent_harness.event import AgentEvent
from agent_harness.providers.base import ChatModel
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.tool_registry import ToolContext, discover_tools, registry, ToolRegistry
from agent_harness.session import load_session, save_session

SYSTEM_PROMPT = "You are a helpful assistant working in a local repository."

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

    if number < 1:
        raise argparse.ArgumentTypeError("Must be a positive integer.")
    return number

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a coding agent in a local workspace"
    )

    parser.add_argument(
        "task",
        nargs="?",
        type=str,
        help="Task for the agent to perform."
    )

    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Interactive mode."
    )

    parser.add_argument(
        "--session-file",
        type=Path,
        default=None,
        help="Load and save an interactive session."
    )

    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Workspace directory. Default to the current directory."
    )

    parser.add_argument(
        "--max-steps",
        type=positive_integer,
        default=10,
        help="Maximum model calls. Default to 10."
    )

    parser.add_argument(
        "--max-tool-calls",
        type=positive_integer,
        default=20,
        help="Maximum tool calls. Default to 20."
    )

    args = parser.parse_args(argv)
    if not args.interactive:
        if args.session_file is not None and not args.interactive:
            parser.error("--session-file requires --interactive.")
        if not args.task or not args.task.strip():
            parser.error("Task must be a non-empty string.")
    else:
        if args.task is not None:
            parser.error("Task is not allowed in interactive mode.")
    

    return args

def run_interactive(
        *,
        model: ChatModel,
        context: ToolContext,
        system_prompt: str,
        tool_registry: ToolRegistry,
        max_steps: int,
        max_tool_calls: int,
        session_path: Path | None = None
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
            max_steps=max_steps,
            on_event=print_event,
            max_tool_calls=max_tool_calls,
            previous_run=previous_run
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
        context = ToolContext(workspace=args.workspace.expanduser())
        model = DeepSeekModel()

        try:
            discover_tools()
            if args.interactive:
                return run_interactive(
                    model=model,
                    context=context,
                    system_prompt=SYSTEM_PROMPT,
                    tool_registry=registry,
                    max_steps=args.max_steps,
                    max_tool_calls=args.max_tool_calls,
                    session_path=(
                        args.session_file.expanduser()
                        if args.session_file is not None
                        else None
                    )
                )
            result = run_agent(
                user_input=args.task,
                model=model,
                context=context,
                system_prompt=SYSTEM_PROMPT,
                tool_registry=registry,
                max_steps=args.max_steps,
                on_event=print_event,
                max_tool_calls=args.max_tool_calls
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