"""Standard equal-weight rank fusion with immutable per-route diagnostics."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math
from numbers import Real
from threading import Event
from typing import Protocol

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.schema import Corpus, Hit
from agent_harness.validation import require_nonblank_string, require_positive_integer


@dataclass(frozen=True)
class RankContribution:
    route: str
    rank: int
    raw_score: float
    rrf_score: float


@dataclass(frozen=True)
class FusedHit:
    hit: Hit
    contributions: tuple[RankContribution, ...]


class Retriever(Protocol):
    @property
    def corpus(self) -> Corpus: ...

    def search(self, query: str, *, top_k: int = 8) -> tuple[Hit, ...]: ...


@dataclass(frozen=True)
class HybridPreparation:
    context: EvidenceContext
    ranking: tuple[FusedHit, ...]


def fuse_rankings(
    corpus: Corpus,
    rankings: Mapping[str, Sequence[Hit]],
    *,
    rank_constant: int = 60,
) -> tuple[FusedHit, ...]:
    """Return the complete candidate union; callers apply their final cutoff.

    Input order defines each route's one-based ranks. Raw score scales do not
    affect fusion. Repeated IDs within one route are invalid, while the same
    canonical evidence appearing in different routes receives one vote per route.
    """
    require_positive_integer(rank_constant, name="rank_constant")
    evidence = {unit.id: unit for unit in corpus.evidence}
    if len(evidence) != len(corpus.evidence):
        raise ValueError("Duplicate evidence IDs in corpus.")
    positions = {unit.id: index for index, unit in enumerate(corpus.evidence)}
    for route in rankings:
        require_nonblank_string(route, name="route")

    contributions: dict[str, list[RankContribution]] = {}
    for route in sorted(rankings):
        seen: set[str] = set()
        for rank, hit in enumerate(rankings[route], 1):
            unit = evidence.get(hit.evidence.id)
            if unit is None or unit != hit.evidence:
                raise ValueError(f"Evidence does not match the canonical corpus: {hit.evidence.id}")
            if unit.id in seen:
                raise ValueError(f"Duplicate evidence in route {route}: {unit.id}")
            seen.add(unit.id)
            if isinstance(hit.score, bool) or not isinstance(hit.score, Real):
                raise ValueError(f"Non-numeric score in route {route}.")
            try:
                raw_score = float(hit.score)
            except OverflowError as error:
                raise ValueError(f"Non-finite score in route {route}.") from error
            if not math.isfinite(raw_score):
                raise ValueError(f"Non-finite score in route {route}.")
            contributions.setdefault(unit.id, []).append(
                RankContribution(route, rank, raw_score, 1 / (rank_constant + rank)))

    fused = [FusedHit(Hit(evidence[identifier], math.fsum(c.rrf_score for c in entries)), tuple(entries))
             for identifier, entries in contributions.items()]
    return tuple(sorted(fused, key=lambda row: (-row.hit.score, positions[row.hit.evidence.id])))


@dataclass(frozen=True)
class HybridKnowledge:
    """Compose caller-owned retrievers; keep traces and cancellation request-local."""

    corpus: Corpus
    bm25: Retriever
    dense: Retriever
    candidate_window: int = 16
    rank_constant: int = 60

    def __post_init__(self) -> None:
        require_positive_integer(self.candidate_window, name="candidate_window")
        require_positive_integer(self.rank_constant, name="rank_constant")
        if not self.corpus.evidence:
            raise ValueError("Knowledge corpus is empty.")
        self._check_corpora()

    def _check_corpora(self) -> None:
        # Fingerprints alone must not hide changed evidence or corpus ordering.
        if any(route.corpus != self.corpus for route in (self.bm25, self.dense)):
            raise ValueError("Both retrievers must use the same canonical corpus.")

    @staticmethod
    def _check_cancel(cancel_event: Event | None) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Hybrid retrieval cancelled.")

    def search_detailed(self, query: str, *, cancel_event: Event | None = None) -> tuple[FusedHit, ...]:
        """Retrieve once per route and return the full union, without a final cutoff."""
        require_nonblank_string(query, name="query")
        self._check_cancel(cancel_event)
        self._check_corpora()
        rankings: dict[str, tuple[Hit, ...]] = {}
        for name, retriever in (("bm25", self.bm25), ("bge-m3", self.dense)):
            self._check_cancel(cancel_event)
            hits = retriever.search(query, top_k=self.candidate_window)
            self._check_cancel(cancel_event)
            self._check_corpora()
            if len(hits) > self.candidate_window:
                raise ValueError(f"Route {name} exceeded the candidate window.")
            rankings[name] = tuple(hits)
        result = fuse_rankings(self.corpus, rankings, rank_constant=self.rank_constant)
        self._check_cancel(cancel_event)
        return result

    def search(self, query: str, *, top_k: int = 8,
               cancel_event: Event | None = None) -> tuple[Hit, ...]:
        require_positive_integer(top_k, name="top_k")
        ranking = self.search_detailed(query, cancel_event=cancel_event)
        return tuple(row.hit for row in ranking[:top_k])

    def prepare_detailed(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                         cancel_event: Event | None = None) -> HybridPreparation:
        require_positive_integer(top_k, name="top_k")
        self._check_cancel(cancel_event)
        # Use the packer's own budget rules before doing expensive route work.
        pack_evidence((), max_reference_tokens=max_reference_tokens)
        ranking = self.search_detailed(query, cancel_event=cancel_event)
        self._check_cancel(cancel_event)
        hits = tuple(row.hit for row in ranking[:top_k])
        context = pack_evidence(hits, max_reference_tokens=max_reference_tokens)
        self._check_cancel(cancel_event)
        return HybridPreparation(context, ranking)

    def prepare(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                cancel_event: Event | None = None) -> EvidenceContext:
        return self.prepare_detailed(query, top_k=top_k, max_reference_tokens=max_reference_tokens,
                                     cancel_event=cancel_event).context
