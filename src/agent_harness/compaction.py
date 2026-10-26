from copy import deepcopy
from typing import Literal
from dataclasses import dataclass
from threading import Event
from openai.types.chat import (
    ChatCompletionMessageParam,
    ChatCompletionToolParam
)
from agent_harness.validation import FrozenModel, NonnegativeInteger
from agent_harness.context import ContextEstimate, ContextEstimator, estimate_context, is_context_over_limit
from agent_harness.history import split_context_turns


class CompactionPolicy(FrozenModel):
    mode: Literal["off", "drop_oldest_turns"] = "off"
    keep_recent_completed_turns: NonnegativeInteger = 1

@dataclass(frozen=True)
class CompactionResult:
    messages: list[ChatCompletionMessageParam]
    estimate: ContextEstimate
    removed_turns: NonnegativeInteger = 0

def compact_old_turns(
    *,
    messages: list[ChatCompletionMessageParam],
    tools: list[ChatCompletionToolParam],
    estimator: ContextEstimator,
    initial_estimate: ContextEstimate,
    max_input_tokens: int | None,
    keep_recent_completed_turns: NonnegativeInteger = 1,
    cancel_event: Event | None = None,
) -> CompactionResult | None:
    if max_input_tokens is None:
        return None
    if cancel_event is not None and cancel_event.is_set():
        return None
    messages = deepcopy(messages)
    if not is_context_over_limit(estimate=initial_estimate, max_input_tokens=max_input_tokens):
        return CompactionResult(
            messages=messages,
            estimate=initial_estimate,
        )
    system_message, turns = split_context_turns(messages=messages)
    if cancel_event is not None and cancel_event.is_set():
        return None
    if len(turns) <= keep_recent_completed_turns+1:
        return CompactionResult(
            messages=messages,
            estimate=initial_estimate,
        )

    compactable_turns, keeping_turns = turns[:-keep_recent_completed_turns-1], turns[-keep_recent_completed_turns-1:]
    keeping_messages = []
    for turn in keeping_turns:
        keeping_messages.extend(turn)

    for i in range(len(compactable_turns)):
        compacted_messages = [system_message]
        for turn in compactable_turns[i+1:]:
            compacted_messages.extend(turn)
        compacted_messages += keeping_messages
        if cancel_event is not None and cancel_event.is_set():
            return None
        compacted_estimate = estimate_context(
            estimator=estimator,
            messages=compacted_messages,
            tools=tools
        )
        if cancel_event is not None and cancel_event.is_set():
            return None
        if not is_context_over_limit(estimate=compacted_estimate, max_input_tokens=max_input_tokens):
            return CompactionResult(
                messages=compacted_messages,
                estimate=compacted_estimate,
                removed_turns=i+1
            )
    if cancel_event is not None and cancel_event.is_set():
        return None
    return CompactionResult(
        messages=messages,
        estimate=initial_estimate
    )
    