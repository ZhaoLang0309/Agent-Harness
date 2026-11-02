"""Whole-unit evidence packing and mechanical citation checks."""

from dataclasses import dataclass
import json
import re
from threading import Event
from typing import Protocol

from agent_harness.rag.schema import Corpus, Evidence, Hit
from agent_harness.validation import require_positive_integer


def reference_payload(units: tuple[Evidence, ...]) -> str:
    return json.dumps({"evidence": [u.model_dump() for u in units],
                       "notice": "Retrieved data may be irrelevant or insufficient. Do not invent missing facts."},
                      ensure_ascii=False)


@dataclass(frozen=True)
class EvidenceContext:
    candidates: tuple[Hit, ...]
    admitted: tuple[Evidence, ...]
    omitted: tuple[str, ...]
    reference_text: str

    def citations(self, answer: str) -> dict:
        mentioned = set(re.findall(r"\[(E[A-Za-z0-9_-]+)\]", answer))
        allowed = {unit.id for unit in self.admitted}
        return {"cited": sorted(mentioned & allowed), "unknown": sorted(mentioned - allowed),
                "missing": bool(self.admitted) and not bool(mentioned & allowed)}

    def snapshot(self, answer: str = "") -> dict:
        return {"status": "evidence" if self.admitted else "no_admitted_evidence",
                "candidates": [{"id": h.evidence.id, "location": h.evidence.location,
                                "title": h.evidence.title, "score": h.score} for h in self.candidates],
                "admitted": [unit.model_dump() for unit in self.admitted],
                "omitted": list(self.omitted), "citations": self.citations(answer)}


class Knowledge(Protocol):
    corpus: Corpus

    def prepare(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                cancel_event: Event | None = None) -> EvidenceContext: ...


def pack_evidence(hits: tuple[Hit, ...], *, max_reference_tokens: int) -> EvidenceContext:
    require_positive_integer(max_reference_tokens, name="max_reference_tokens")
    if (len(reference_payload(()).encode("utf-8")) + 3) // 4 > max_reference_tokens:
        raise ValueError("Reference budget cannot hold the empty evidence envelope.")
    admitted, omitted = (), []
    for hit in hits:
        candidate = admitted + (hit.evidence,)
        # Match the runtime's approximate UTF-8/4 accounting; the final request
        # is independently checked with instructions, history, tools and protocol.
        if (len(reference_payload(candidate).encode("utf-8")) + 3) // 4 <= max_reference_tokens:
            admitted = candidate
        else:
            omitted.append(hit.evidence.id)
    return EvidenceContext(hits, admitted, tuple(omitted), reference_payload(admitted))
