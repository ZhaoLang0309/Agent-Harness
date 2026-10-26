from threading import Event
from typing import Literal

from openai.types.chat import ChatCompletionToolParam

from agent_harness.compaction import compact_old_turns
from agent_harness.config import RunLimits
from agent_harness.context import (
    ContextEstimator,
    JsonHeuristicEstimator,
    estimate_context,
    is_context_over_limit,
)
from agent_harness.event import ContextCompactedEvent, ContextEstimatedEvent
from agent_harness.run_state import RunState


def prepare_context(
    *,
    state: RunState,
    tools: list[ChatCompletionToolParam],
    limits: RunLimits,
    estimator: ContextEstimator | None,
    cancel_event: Event | None,
) -> Literal["cancelled", "context_limit_exceeded"] | None:
    """Return a stop reason, or None when the request may proceed.

    Candidate search is isolated; only a fitting result replaces state.messages.
    Finishing the run and recording model/tool counters remain the loop's job.
    """
    if cancel_event is not None and cancel_event.is_set():
        return "cancelled"
    if estimator is None:
        if limits.max_input_tokens is None:
            return None
        estimator = JsonHeuristicEstimator()

    estimate = estimate_context(estimator=estimator, messages=state.messages, tools=tools)
    if cancel_event is not None and cancel_event.is_set():
        return "cancelled"
    if state.on_event is not None:
        state.on_event(ContextEstimatedEvent(
            run_id=state.run_id,
            step=state.model_calls + 1,
            estimated_input_tokens=estimate.estimated_input_tokens,
            method=estimate.method,
            max_input_tokens=limits.max_input_tokens,
        ))
    if cancel_event is not None and cancel_event.is_set():
        return "cancelled"
    if not is_context_over_limit(estimate=estimate, max_input_tokens=limits.max_input_tokens):
        return None
    if limits.compaction.mode == "off":
        return "context_limit_exceeded"

    result = compact_old_turns(
        messages=state.messages,
        tools=tools,
        estimator=estimator,
        initial_estimate=estimate,
        max_input_tokens=limits.max_input_tokens,
        keep_recent_completed_turns=limits.compaction.keep_recent_completed_turns,
        cancel_event=cancel_event,
    )
    if result is None:
        return "cancelled"
    if result.removed_turns == 0:
        return "context_limit_exceeded"
    if cancel_event is not None and cancel_event.is_set():
        return "cancelled"

    state.messages = result.messages
    if state.on_event is not None:
        state.on_event(ContextCompactedEvent(
            run_id=state.run_id,
            step=state.model_calls + 1,
            removed_turns=result.removed_turns,
            estimated_input_tokens_before=estimate.estimated_input_tokens,
            estimated_input_tokens_after=result.estimate.estimated_input_tokens,
            method=result.estimate.method,
        ))
    if cancel_event is not None and cancel_event.is_set():
        return "cancelled"
    return None
