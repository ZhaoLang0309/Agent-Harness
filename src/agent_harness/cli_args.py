"""CLI arguments and defaults, independent of clients and command execution."""

import argparse
from pathlib import Path

from agent_harness.config import RunLimits
from agent_harness.validation import require_nonblank_string, require_positive_integer, require_nonnegative_integer


SYSTEM_PROMPT = (
    "You are a helpful assistant. "
    "Use the available tools when needed to complete the user's request."
)


def positive_integer(value: str) -> int:
    try:
        number = int(value)
        return require_positive_integer(number, name="Value")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Must be a positive integer.") from error

def nonnegative_integer(value: str) -> int:
    try:
        number = int(value)
        return require_nonnegative_integer(number, name="Value")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Must be a nonnegative integer.") from error

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    defaults = RunLimits()
    parser = argparse.ArgumentParser(
        description="Run an AI agent in a local workspace"
    )

    common_parser = argparse.ArgumentParser(add_help=False)

    common_parser.add_argument(
        "--max-tool-recoveries", type=nonnegative_integer, default=None,
        help="Enable bounded model-directed tool repair; stop after this many recovery decisions.",
    )

    common_parser.add_argument("--async", dest="async_mode", action="store_true",
                               help="Use the async runtime and model adapter.")
    common_parser.add_argument("--stream", action="store_true",
                               help="Display provisional text deltas; implies --async.")
    common_parser.add_argument("--mcp-config", type=Path,
                               help="Explicit local stdio MCP JSON config; implies --async.")
    common_parser.add_argument("--instruction-file", dest="instruction_files", type=Path,
                               action="append", default=[], metavar="PATH",
                               help="Append a workspace instruction file; repeat in precedence order.")

    common_parser.add_argument(
        "--approval-mode",
        choices=["ask", "allow", "deny"],
        default="ask",
    )

    common_parser.add_argument(
        "--max-model-retries",
        type=int,
        default=defaults.retry.max_retries,
        help="Maximum times to retry calling model."
    )

    common_parser.add_argument(
        "--retry-base-delay",
        type=float,
        default=defaults.retry.base_delay_seconds,
        help="Base delay seconds between model retries."
    )

    common_parser.add_argument(
        "--retry-max-delay",
        type=float,
        default=defaults.retry.max_delay_seconds,
        help="Maximum delay seconds between model retries."
    )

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

    common_parser.add_argument(
        "--trace-file",
        type=Path,
        default=None,
        help="Append lifecycle events to a JSONL file."
    )

    common_parser.add_argument(
        "--max-input-tokens",
        type=positive_integer,
        default=defaults.max_input_tokens,
        help="Estimated input-token budget for each model request.",
    )
    common_parser.add_argument(
        "--context-compaction",
        choices=["off", "drop_oldest_turns"],
        default=defaults.compaction.mode,
        help="Strategy for compacting context when the input budget is exceeded.",
    )
    common_parser.add_argument(
        "--keep-recent-completed-turns",
        type=nonnegative_integer,
        default=defaults.compaction.keep_recent_completed_turns,
        help="Completed turns to protect in addition to the current turn.",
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
