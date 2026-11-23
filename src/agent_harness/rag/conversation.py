"""Conversation-scoped reuse and the evidence ledger for one model attempt."""

import json
from dataclasses import dataclass
from functools import partial
from threading import Event
from typing import Literal

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.schema import Evidence, Hit
from agent_harness.rag.versioned import KnowledgeSnapshot, VersionedKnowledge
from agent_harness.references import RequestProjection, with_reference

type KnowledgeMode = Literal["auto", "required", "fresh"]


@dataclass(frozen=True)
class ReusableEvidence:
    revision: str
    units: tuple[Evidence, ...]


def project_request_messages(messages, *, reference: str, format_instructions: str, omit_system_suffix: str = ""):
    # Keep user wording for follow-ups, but previous assistant text and tool
    # arguments are not a source of knowledge. Preserve tool call pairing.
    current = max(index for index, message in enumerate(messages) if message["role"] == "user")
    projected = []
    for message in messages[:current]:
        if message["role"] == "assistant":
            if message.get("tool_calls"):
                projected.append({"role": "assistant", "tool_calls": [
                    {**call, "function": {**call["function"], "arguments": "{}"}}
                    for call in message["tool_calls"]
                ]})
            else:
                projected.append({"role": "assistant", "content": "[Earlier answer omitted from knowledge context.]"})
        elif message["role"] == "tool":
            projected.append({**message, "content": '{"status":"historical_observation"}'})
        else:
            projected.append(message)
    system = projected[0]["content"].removesuffix(omit_system_suffix)
    projected[0] = {**projected[0], "content": system + format_instructions}
    return with_reference(projected + messages[current:], reference)


@dataclass
class KnowledgeAttempt:
    source: VersionedKnowledge
    mode: KnowledgeMode
    cached: ReusableEvidence | None
    evidence: EvidenceContext | None = None
    pinned: KnowledgeSnapshot | None = None
    attempted: bool = False
    searched: bool = False
    unavailable: bool = False
    conflicted: bool = False
    operation: str | None = None
    source_ids: frozenset[str] | None = None
    resolved_query: str | None = None

    def __post_init__(self):
        if self.cached is not None and self.source_ids is not None:
            units = tuple(unit for unit in self.cached.units if unit.source_id in self.source_ids)
            self.cached = ReusableEvidence(self.cached.revision, units) if units else None

    @property
    def revision(self) -> str | None:
        return self.pinned.revision if self.pinned is not None else None

    def valid(self) -> bool:
        if self.pinned is not None and self.pinned is not self.source.acquire_snapshot():
            self.conflicted = True
        return not self.conflicted

    def capture_projection(self, *, format_instructions: str, omit_system_suffix: str = "") -> RequestProjection:
        reference = json.loads(self.evidence.reference_text) if self.evidence else {"evidence": []}
        reference["mode"] = self.mode
        if self.resolved_query is not None:
            reference["resolved_service_query"] = self.resolved_query
        if (self.cached is not None and self.mode != "fresh"
                and self.cached.revision == self.source.read_current_revision()):
            reference["reusable_evidence"] = [
                {"id": unit.id, "title": unit.title, "location": unit.location}
                for unit in self.cached.units
            ]
        return partial(project_request_messages, reference=json.dumps(reference, ensure_ascii=False),
                       format_instructions=format_instructions, omit_system_suffix=omit_system_suffix)

    def lookup(self, operation: str, query: str, ids: list[str], signal: Event | None) -> dict:
        if not self.valid():
            return {"status": "version_conflict"}
        snapshot = self.source.acquire_snapshot()
        if operation == "reuse":
            if self.mode == "fresh" and not self.searched:
                return {"status": "fresh_search_required"}
            if self.cached is None or self.cached.revision != snapshot.revision:
                return {"status": "stale_or_missing_evidence"}
            available = {unit.id: unit for unit in self.cached.units}
            if not ids or not set(ids) <= available.keys():
                return {"status": "unknown_evidence_ids"}
            evidence = pack_evidence(tuple(Hit(available[key], 0.0) for key in dict.fromkeys(ids)),
                                     max_reference_tokens=4000)
        else:
            try:
                options = {"source_ids": self.source_ids} if self.source_ids is not None else {}
                evidence = snapshot.knowledge.prepare(query, cancel_event=signal, **options)
            except InterruptedError:
                if signal is not None and signal.is_set():
                    return {"status": "cancelled"}
                self.unavailable = True
                return {"status": "unavailable"}
            except Exception:
                # Local model and index exceptions can contain paths or source data.
                self.unavailable = True
                return {"status": "unavailable"}
        if signal is not None and signal.is_set():
            return {"status": "cancelled"}
        if snapshot is not self.source.acquire_snapshot() or not self.valid():
            self.conflicted = True
            return {"status": "version_conflict"}
        self.evidence, self.operation, self.unavailable = evidence, operation, False
        self.pinned = snapshot
        self.searched |= operation == "search" and bool(evidence.admitted)
        return {"status": "evidence" if evidence.admitted else "no_admitted_evidence",
                "evidence_ids": [unit.id for unit in evidence.admitted]}
