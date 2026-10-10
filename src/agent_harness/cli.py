import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from openai import APIError

from agent_harness.agent_loop import run_agent
from agent_harness.event import AgentEvent
from agent_harness.providers.deepseek import DeepSeekModel
from agent_harness.tool_registry import ToolContext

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
        help="Task for the agent to perform."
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

    args = parser.parse_args(argv)
    if not args.task.strip():
        parser.error("Task must be a non-empty string.")

    return args

def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_dotenv(dotenv_path=Path.cwd() / ".env")

    try:
        context = ToolContext(workspace=args.workspace.expanduser())
        model = DeepSeekModel()

        try:
            result = run_agent(
                user_input=args.task,
                model=model,
                context=context,
                max_steps=args.max_steps,
                on_event=print_event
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
        f"model calls: {result.model_calls}",
        file=sys.stderr
    )

    return 0 if result.termination_reason == "completed" else 2

if __name__ == "__main__":
    raise SystemExit(main())