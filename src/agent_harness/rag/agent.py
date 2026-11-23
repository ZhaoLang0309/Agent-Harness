"""Run a buffered knowledge turn through the shared model/tool runtime."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from functools import partial
import json
import logging
from threading import Event

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.event import AgentEventHandler
from agent_harness.providers.base import AsyncChatModel
from agent_harness.rag.answer import (
    ANSWER_OUTPUT_INSTRUCTIONS, AnswerFailure, AnswerIssue, AnswerValidationError, ConversationAnswer,
    answer_format_instructions, validate_final_answer,
)
from agent_harness.rag.context import pack_evidence
from agent_harness.rag.conversation import KnowledgeAttempt, KnowledgeMode, ReusableEvidence
from agent_harness.rag.plan import HandlingPlan, plan_format_instructions, validate_final_plan
from agent_harness.rag.tools import knowledge_tools
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.run_state import AgentRun
from agent_harness.service_routing import PlanPrerequisite
from agent_harness.tool_registry import ToolContext
from agent_harness.tool_registry import ToolRegistry
from agent_harness.usage import RunUsage


@dataclass(frozen=True)
class KnowledgeRun:
    status: str
    run: AgentRun | None = None
    answer: ConversationAnswer | None = None
    retrieval: dict | None = None
    failure_category: AnswerFailure | None = None
    recovery_attempted: bool = False
    validation_issues: tuple[AnswerIssue, ...] = ()
    plan: HandlingPlan | None = None


def _merge_usage(runs: list[AgentRun]) -> RunUsage:
    totals = RunUsage().model_dump()
    for run in runs:
        for key, value in (run.usage or RunUsage()).model_dump().items():
            totals[key] += value
    return RunUsage(**totals)


async def run_knowledge_turn(*, prompt: str, system_prompt: str,
                             model_factory: Callable[[], AbstractAsyncContextManager[AsyncChatModel]],
                             context: ToolContext, limits: RunLimits, source: VersionedKnowledge,
                             mode: KnowledgeMode, cached: ReusableEvidence | None,
                             previous_run: AgentRun | None, cancel_event: Event,
                             on_event: AgentEventHandler, request_instructions: str = "",
                             configure_tools: Callable[[ToolRegistry], ToolRegistry] | None = None,
                             source_ids: frozenset[str] | None = None, resolved_query: str | None = None,
                             plan_requested: bool = False, prerequisite: PlanPrerequisite | None = None) -> KnowledgeRun:
    runs: list[AgentRun] = []
    output_instructions = plan_format_instructions(prerequisite) if plan_requested else answer_format_instructions()
    remaining = limits
    for index in range(2):
        attempt = KnowledgeAttempt(source, mode if index == 0 else "fresh", cached if index == 0 else None,
                                   source_ids=source_ids, resolved_query=resolved_query)

        def observe(event):
            if event.kind == "tool_started" and event.name == "knowledge_lookup":
                attempt.attempted = True
            on_event(event)

        async with model_factory() as model:
            registry = knowledge_tools(attempt)
            if configure_tools is not None:
                registry = configure_tools(registry)
            run = await run_agent_async(
                user_input=prompt, system_prompt=system_prompt, model=model, context=context,
                tool_registry=registry, limits=remaining, previous_run=previous_run,
                cancel_event=cancel_event, on_event=observe,
                capture_projection=partial(
                    attempt.capture_projection, format_instructions=output_instructions + request_instructions,
                    omit_system_suffix=ANSWER_OUTPUT_INSTRUCTIONS if plan_requested else "",
                ),
                context_valid=attempt.valid,
            )
        runs.append(run)
        if cancel_event.is_set() or run.termination_reason == "cancelled":
            status = "cancelled"
            break
        if run.termination_reason != "context_invalidated" and attempt.valid():
            status = run.termination_reason
            break
        status = "knowledge_conflict"
        steps = limits.max_steps - run.model_calls
        calls = limits.max_tool_calls - run.tool_calls
        if index or steps < 2 or calls < 1:
            break
        remaining = limits.model_copy(update={"max_steps": steps, "max_tool_calls": calls})

    if attempt.unavailable and status not in ("cancelled", "knowledge_conflict"):
        status = "knowledge_unavailable"
    if status != "completed":
        return KnowledgeRun(status, recovery_attempted=len(runs) > 1)
    plan = None
    try:
        if plan_requested:
            plan, answer = validate_final_plan(run.answer or "", attempt, prerequisite)
        else:
            answer = validate_final_answer(run.answer or "", attempt)
    except AnswerValidationError as error:
        logging.getLogger(__name__).warning(
            "knowledge_answer_validation_failed %s",
            json.dumps({"category": error.category,
                        "issues": [issue.model_dump() for issue in error.issues]}),
        )
        return KnowledgeRun("invalid_knowledge_answer", failure_category=error.category,
                            recovery_attempted=len(runs) > 1, validation_issues=error.issues)
    run.model_calls = sum(item.model_calls for item in runs)
    run.tool_calls = sum(item.tool_calls for item in runs)
    run.usage = _merge_usage(runs)
    run.answer = plan.display() if plan is not None else answer.display()
    run.messages[-1]["content"] = run.answer
    retrieval = (attempt.evidence or pack_evidence((), max_reference_tokens=4000)).snapshot(run.answer)
    if attempt.evidence is None:
        retrieval["status"] = "no_usable_evidence" if attempt.attempted else "not_requested"
    retrieval.update(knowledge_base_id=source.knowledge_base_id, revision=attempt.revision,
                     index_identity=source.index_identity,
                     operation=attempt.operation, recovery_attempted=len(runs) > 1)
    return KnowledgeRun(status, run, answer, retrieval, plan=plan)
