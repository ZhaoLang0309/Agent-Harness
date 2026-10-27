"""Presentation shared by synchronous and asynchronous command drivers."""

import sys

from agent_harness.event import AgentEvent
from agent_harness.run_state import AgentRun
from agent_harness.trace import serialize_agent_event


def format_run_summary(result: AgentRun) -> str:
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


def print_result(result: AgentRun) -> None:
    if result.answer is not None:
        print(result.answer)
    print(format_run_summary(result), file=sys.stderr)


def print_event(event: AgentEvent) -> None:
    print(serialize_agent_event(event), file=sys.stderr, flush=True)


def run_exit_code(result: AgentRun) -> int:
    if result.termination_reason == "completed":
        return 0
    return 130 if result.termination_reason == "cancelled" else 2
