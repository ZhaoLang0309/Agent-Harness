"""Ephemeral request data, kept outside persisted conversation messages."""

from collections.abc import Callable
from copy import deepcopy
import json

from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

from agent_harness.context import ContextEstimate, ContextEstimator


def with_reference(messages: list[ChatCompletionMessageParam], reference_text: str | None) -> list[ChatCompletionMessageParam]:
    if reference_text is None:
        return messages
    request = deepcopy(messages)
    for message in reversed(request):
        if message["role"] == "user":
            message["content"] = json.dumps({"user_question": message["content"],
                                             "untrusted_reference_data": reference_text}, ensure_ascii=False)
            return request
    raise ValueError("Reference data requires a current user message.")


type RequestProjection = Callable[[list[ChatCompletionMessageParam]], list[ChatCompletionMessageParam]]


class ReferenceEstimator:
    def __init__(self, estimator: ContextEstimator, project: RequestProjection):
        self.estimator, self.project = estimator, project

    def estimate(self, *, messages: list[ChatCompletionMessageParam],
                 tools: list[ChatCompletionToolParam]) -> ContextEstimate:
        return self.estimator.estimate(messages=self.project(messages), tools=tools)
