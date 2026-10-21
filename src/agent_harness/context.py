from copy import deepcopy
from typing import Protocol
from openai.types.chat import (
    ChatCompletionMessageParam,
    ChatCompletionToolParam
)

from agent_harness.context_serialization import serialized_request_size
from agent_harness.validation import (
    FrozenModel,
    NonnegativeInteger,
    NonblankString
)

class ContextEstimate(FrozenModel):
    estimated_input_tokens: NonnegativeInteger
    method: NonblankString

class ContextEstimator(Protocol):
    def estimate(
        self,
        *,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam]
    ) -> ContextEstimate:
        ...

class JsonHeuristicEstimator:
    def estimate(
        self,
        *,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam]
    ) -> ContextEstimate:
        return ContextEstimate(
            estimated_input_tokens=(serialized_request_size(
                messages=messages,
                tools=tools
            ) + 4 - 1) // 4,
            method="json-utf8-div4-v1"
        )

def estimate_context(
        *,
        estimator: ContextEstimator,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam]
) -> ContextEstimate:
    estimate = estimator.estimate(
        messages=deepcopy(messages),
        tools=deepcopy(tools)
    )

    if not isinstance(estimate, ContextEstimate):
        raise TypeError("Context estimator must return ContextEstimate.")

    return estimate

def is_context_over_limit(
        *,
        estimate: ContextEstimate,
        max_input_tokens: int | None
) -> bool:
    if max_input_tokens is None:
        return False
    if estimate.estimated_input_tokens > max_input_tokens:
        return True
    else:
        return False