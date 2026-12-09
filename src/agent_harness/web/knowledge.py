"""Grounded-mode session envelope and fixed application instructions."""

from dataclasses import asdict
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field

from agent_harness.business_lookup import BusinessNumber
from agent_harness.service_reads import ReadOutcome
from agent_harness.hosting_acceptance import AcceptanceResult
from agent_harness.cases import CaseAction, CaseSelection
from agent_harness.history_validation import validate_history_protocol
from agent_harness.rag.schema import Evidence
from agent_harness.rag.answer import AnswerFailure, AnswerIssue, ConversationAnswer
from agent_harness.rag.conversation import KnowledgeMode, ReusableEvidence
from agent_harness.rag.plan import HandlingPlan
from agent_harness.run_state import AgentRun
from agent_harness.service_routing import PendingRoute, RoutingDecision
from agent_harness.session import write_text_atomic
from agent_harness.session_schema import SessionMessage, SessionPayload
from agent_harness.validation import FrozenModel, NonblankString
from agent_harness.web.run_metrics import RunMetrics


class Candidate(FrozenModel):
    id: str
    location: str
    title: str
    score: float


class CitationCheck(FrozenModel):
    cited: list[str]
    unknown: list[str]
    missing: bool


class RetrievalSnapshot(FrozenModel):
    status: Literal["evidence", "no_admitted_evidence", "not_requested", "no_usable_evidence"]
    knowledge_base_id: NonblankString
    revision: str | None
    index_identity: NonblankString
    operation: Literal["search", "reuse"] | None
    recovery_attempted: bool
    candidates: list[Candidate] = Field(max_length=8)
    admitted: list[Evidence] = Field(max_length=8)
    omitted: list[str] = Field(max_length=8)
    citations: CitationCheck


class KnowledgeTurn(FrozenModel):
    id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    mode: KnowledgeMode | None = None
    prompt: NonblankString
    retrieval: RetrievalSnapshot
    structured_answer: ConversationAnswer
    metrics: RunMetrics | None = None
    routing: RoutingDecision | None = None
    service_name: str | None = None
    pending_route: PendingRoute | None = None
    plan: HandlingPlan | None = None


class FailedKnowledgeTurn(FrozenModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    mode: KnowledgeMode
    prompt: NonblankString
    status: NonblankString
    failure_category: AnswerFailure | None = None
    validation_issues: list[AnswerIssue] = Field(default_factory=list, max_length=8)
    recovery_attempted: bool = False
    metrics: RunMetrics | None = None
    routing: RoutingDecision | None = None
    service_name: str | None = None


class RoutingTurn(FrozenModel):
    id: str
    mode: KnowledgeMode
    prompt: NonblankString
    route_reply: NonblankString
    routing: RoutingDecision
    pending_route: PendingRoute | None = None
    metrics: RunMetrics | None = None
    acceptance: AcceptanceResult | None = None
    active_application_number: BusinessNumber | None = None


class HostingLookupTurn(FrozenModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    mode: KnowledgeMode
    prompt: NonblankString
    routing: RoutingDecision
    service_name: str
    business_lookup: ReadOutcome
    business_reply: NonblankString
    case_action: CaseAction | None = None
    active_application_number: BusinessNumber | None = None
    metrics: RunMetrics | None = None


class KnowledgeSession(FrozenModel):
    version: Literal[1] = 1
    session: SessionPayload | None
    knowledge_turns: list[KnowledgeTurn | RoutingTurn | FailedKnowledgeTurn | HostingLookupTurn] = Field(max_length=20)
    case_selection: CaseSelection | None = None
    prior_chat: list[SessionMessage] = Field(default_factory=list)


def save_knowledge_session(path: Path, run: AgentRun | None, turns: list[dict], *,
                           case_selection: CaseSelection | None = None, prior_chat: list | None = None) -> None:
    session = {"version": 1, "run": asdict(run)} if run is not None else None
    envelope = KnowledgeSession.model_validate({"session": session, "knowledge_turns": turns,
                                                "case_selection": case_selection, "prior_chat": prior_chat or []})
    if envelope.session is not None:
        validate_history_protocol(envelope.session.run.messages)
    write_text_atomic(path=path, content=envelope.model_dump_json(indent=2))


def load_knowledge_session(path: Path, *, prior_chat: list | None = None) -> tuple[AgentRun | None, list[dict], CaseSelection | None]:
    if path.stat().st_size > 8388608:
        raise ValueError("Knowledge session is too large.")
    envelope = KnowledgeSession.model_validate_json(path.read_bytes())
    if prior_chat is not None:
        prior_chat.extend(message.model_dump(exclude_unset=True) for message in envelope.prior_chat)
    result = None
    if envelope.session is not None:
        run = envelope.session.run
        validate_history_protocol(run.messages)
        result = AgentRun(answer=run.answer, termination_reason=run.termination_reason,
                          model_calls=run.model_calls, tool_calls=run.tool_calls, usage=run.usage,
                          messages=[m.model_dump(exclude_unset=True) for m in run.messages])
    turns = []
    for ordinal, turn in enumerate(envelope.knowledge_turns):
        exclude = {"routing", "service_name", "pending_route"} if not turn.routing else set()
        if isinstance(turn, KnowledgeTurn) and turn.plan is None:
            exclude.add("plan")
        if isinstance(turn, HostingLookupTurn) and turn.case_action is None:
            exclude.add("case_action")
        if isinstance(turn, RoutingTurn) and turn.acceptance is None:
            exclude.update({"acceptance", "active_application_number"})
        record = turn.model_dump(exclude=exclude)
        if turn.id is None:
            record["id"] = uuid5(NAMESPACE_URL, f"agent-harness:{path.stem}:{ordinal}").hex
        turns.append(record)
    if result is not None:
        latest = next((turn for turn in reversed(turns) if "structured_answer" in turn), None)
        if latest is not None and latest["metrics"] is None:
            last_prompt = next(message["content"] for message in reversed(result.messages) if message["role"] == "user")
            answer = ConversationAnswer.model_validate(latest["structured_answer"])
            if latest["prompt"] == last_prompt and answer.display() == result.answer:
                latest["metrics"] = RunMetrics(model_calls=result.model_calls, tool_calls=result.tool_calls,
                                               usage=result.usage).model_dump()
    return result, turns, envelope.case_selection


def reusable_evidence(turns: list[dict], *, index_identity: str) -> ReusableEvidence | None:
    for turn in reversed(turns):
        retrieval = turn.get("retrieval")
        if retrieval and retrieval["status"] == "evidence":
            if retrieval["index_identity"] != index_identity or retrieval["revision"] is None:
                return None
            return ReusableEvidence(retrieval["revision"],
                                    tuple(Evidence.model_validate(unit) for unit in retrieval["admitted"]))
    return None
