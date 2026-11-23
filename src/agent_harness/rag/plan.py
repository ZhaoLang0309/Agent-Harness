"""Structure and evidence checks for read-only handling plans."""

import json
import re
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from agent_harness.rag.answer import AnswerValidationError, ConversationAnswer, validate_final_answer
from agent_harness.rag.conversation import KnowledgeAttempt
from agent_harness.service_routing import PlanPrerequisite
from agent_harness.validation import FrozenModel, NonblankString


class PlanCheckpoint(FrozenModel):
    text: NonblankString = Field(max_length=500)
    basis: Literal["source", "suggested"]
    evidence_ids: list[str] = Field(max_length=8)


class PlanStep(FrozenModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    actor: NonblankString = Field(max_length=80)
    action: NonblankString = Field(max_length=800)
    prerequisite_ids: list[str] = Field(max_length=8)
    evidence_ids: list[str] = Field(max_length=8)
    status: Literal["proposed", "blocked"]
    checkpoint: PlanCheckpoint | None


class PlanGap(FrozenModel):
    detail: NonblankString = Field(max_length=500)
    affected_step_ids: list[str] = Field(max_length=8)


class HandlingPlan(FrozenModel):
    goal: NonblankString = Field(max_length=500)
    steps: list[PlanStep] = Field(max_length=8)
    gaps: list[PlanGap] = Field(max_length=8)
    question: NonblankString | None = Field(default=None, max_length=240)

    @model_validator(mode="after")
    def coherent(self):
        prose = [self.goal, self.question or "", *(gap.detail for gap in self.gaps)]
        for step in self.steps:
            prose.extend((step.actor, step.action, step.checkpoint.text if step.checkpoint else ""))
        if any(re.search(r"\[E[A-Za-z0-9_-]+\]", value) for value in prose):
            raise ValueError("Put citations in evidence_ids rather than plan text.")
        if self.question is not None:
            if self.steps or self.gaps:
                raise ValueError("A clarification cannot include steps or evidence gaps.")
            return self
        states = {}
        for step in self.steps:
            if step.id in states or len(set(step.prerequisite_ids)) != len(step.prerequisite_ids):
                raise ValueError("Step and dependency IDs must be unique.")
            if not set(step.prerequisite_ids) <= states.keys():
                raise ValueError("Dependencies must refer to earlier steps.")
            if len(set(step.evidence_ids)) != len(step.evidence_ids):
                raise ValueError("Step evidence IDs must be unique.")
            if step.status == "proposed" and (
                not step.evidence_ids or any(states[key] == "blocked" for key in step.prerequisite_ids)
            ):
                raise ValueError("A proposed step requires evidence and unblocked dependencies.")
            checkpoint = step.checkpoint
            if checkpoint is not None and (
                (checkpoint.basis == "source" and not checkpoint.evidence_ids)
                or (checkpoint.basis == "suggested" and checkpoint.evidence_ids)
                or len(set(checkpoint.evidence_ids)) != len(checkpoint.evidence_ids)
                or not set(checkpoint.evidence_ids) <= set(step.evidence_ids)
            ):
                raise ValueError("Checkpoint evidence must match its basis and be cited by the step.")
            states[step.id] = step.status
        blocked = {key for key, status in states.items() if status == "blocked"}
        affected = {key for gap in self.gaps for key in gap.affected_step_ids}
        if affected != blocked:
            raise ValueError("Evidence gaps must account for exactly the blocked steps.")
        if not self.steps and not self.gaps:
            raise ValueError("A plan requires steps or an explicit evidence gap.")
        return self

    @property
    def citations(self) -> list[str]:
        return list(dict.fromkeys(identifier for step in self.steps for identifier in step.evidence_ids))

    def display(self) -> str:
        sections = [self.goal]
        for index, step in enumerate(self.steps, start=1):
            label = "Blocked: " if step.status == "blocked" else ""
            lines = [f"{index}. {label}{step.actor} — {step.action}"]
            if step.prerequisite_ids:
                lines.append("   Prerequisites: " + ", ".join(step.prerequisite_ids))
            if step.checkpoint:
                basis = "Source requirement" if step.checkpoint.basis == "source" else "Suggested check"
                lines.append(f"   {basis}: {step.checkpoint.text}")
            lines.extend(f"   [{identifier}]" for identifier in step.evidence_ids)
            sections.append("\n".join(lines))
        sections.extend(f"Evidence gap: {gap.detail}" for gap in self.gaps)
        return "\n\n".join(sections)


def validate_final_plan(text: str, attempt: KnowledgeAttempt,
                        prerequisite: PlanPrerequisite | None) -> tuple[HandlingPlan | None, ConversationAnswer]:
    try:
        plan = HandlingPlan.model_validate_json(text)
    except ValidationError as error:
        # An unavailable critical prerequisite still has a host-authored result.
        plan = None
        category = {"json_invalid": "invalid_json", "missing": "missing_fields"}.get(
            error.errors(include_input=False)[0]["type"], "invalid_field_values")

    if plan is not None and plan.question is not None:
        return None, ConversationAnswer(basis="knowledge", status="needs_clarification", answer=plan.question,
                                        citations=[], missing_information=[plan.question])
    if attempt.evidence is None:
        raise AnswerValidationError("lookup_required")
    admitted = {unit.id: unit for unit in attempt.evidence.admitted
                if attempt.source_ids is None or unit.source_id in attempt.source_ids}
    if prerequisite is not None:
        required_ids = {identifier for identifier, unit in admitted.items() if prerequisite.supported_by(unit)}
        if not required_ids:
            plan = HandlingPlan(goal=prerequisite.description, steps=[
                PlanStep(id="procedure", actor="用户", action=prerequisite.blocked_action, prerequisite_ids=[],
                         evidence_ids=[], status="blocked", checkpoint=None),
            ], gaps=[PlanGap(detail=prerequisite.missing_evidence, affected_step_ids=["procedure"])])
        elif plan is not None:
            grounded_paths = set()
            for step in plan.steps:
                if step.status == "blocked":
                    continue
                if not (required_ids.intersection(step.evidence_ids) or grounded_paths.intersection(step.prerequisite_ids)):
                    raise AnswerValidationError("grounding_required")
                grounded_paths.add(step.id)

    if plan is None:
        raise AnswerValidationError(category)
    if not set(plan.citations) <= admitted.keys():
        raise AnswerValidationError("invalid_citations")
    proposed = any(step.status == "proposed" for step in plan.steps)
    if proposed:
        answer = ConversationAnswer(basis="knowledge", status="answered", answer=plan.goal,
                                    citations=plan.citations, missing_information=[])
        validate_final_answer(answer.model_dump_json(), attempt)
    else:
        answer = ConversationAnswer(basis="knowledge", status="insufficient_evidence", answer=plan.goal,
                                    citations=[], missing_information=[gap.detail for gap in plan.gaps])
    return plan, answer


def plan_format_instructions(prerequisite: PlanPrerequisite | None) -> str:
    guard = ""
    if prerequisite is not None:
        guard = (
            f" This procedure requires evidence from {prerequisite.source_id} at {prerequisite.location}. "
            "Search for that prerequisite. Each proposed action must cite the prerequisite "
            "or depend on an earlier proposed step that establishes it."
        )
    return (
        "\nHandling plan final output. Return only one JSON object matching the schema below. "
        "Use the user's language. If a user detail changes which procedure applies, use question "
        "and leave steps and gaps empty. Otherwise perform a scoped knowledge lookup. Put steps in "
        "prerequisite order and cite admitted evidence IDs in evidence_ids only. An actor is the person "
        "or organization expected to perform an action. A checkpoint is a future observable check. "
        "A source checkpoint cites supporting evidence included in its step; a suggested checkpoint has "
        "no evidence IDs. Use blocked for a step whose critical prerequisite lacks evidence and for "
        "any step that depends on it. Map critical evidence gaps to those blocked step IDs. Map noncritical "
        "gaps to an empty affected_step_ids list and retain supported actions. Never invent timing or "
        "claim submission, approval, or completion."
        + guard + "\n" + json.dumps(HandlingPlan.model_json_schema(), ensure_ascii=False)
    )
