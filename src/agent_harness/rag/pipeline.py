"""The local baseline: hybrid candidates, reranking, then budgeted context."""

from dataclasses import dataclass
import math
from numbers import Real
from threading import Event
from time import perf_counter

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.hybrid import FusedHit, HybridKnowledge, Retriever
from agent_harness.rag.schema import Corpus, Hit
from agent_harness.validation import require_positive_integer


@dataclass(frozen=True)
class RAGPreparation:
    context: EvidenceContext
    ranking: tuple[FusedHit, ...]
    reranked: tuple[Hit, ...]
    timings: dict[str, float]


class RAGPipeline:
    def __init__(self, corpus: Corpus, bm25: Retriever, dense: Retriever, reranker):
        self.corpus, self.reranker = corpus, reranker
        self.hybrid = HybridKnowledge(corpus, bm25, dense, candidate_window=16)

    @staticmethod
    def _check_cancel(signal):
        if signal is not None and signal.is_set():
            raise InterruptedError("Local RAG preparation cancelled.")

    def prepare_detailed(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                         cancel_event: Event | None = None, source_ids: frozenset[str] | None = None) -> RAGPreparation:
        require_positive_integer(top_k, name="top_k")
        pack_evidence((), max_reference_tokens=max_reference_tokens)
        started = perf_counter()
        ranking = self.hybrid.search_detailed(query, cancel_event=cancel_event)
        if source_ids is not None:
            ranking = tuple(row for row in ranking if row.hit.evidence.source_id in source_ids)
        retrieved = perf_counter()
        units = tuple(row.hit.evidence for row in ranking)
        scores = list(self.reranker.score(query, units, cancel_event=cancel_event)) if units else []
        self._check_cancel(cancel_event)
        if len(scores) != len(units) or any(isinstance(s, bool) or not isinstance(s, Real)
                                            or not math.isfinite(s) for s in scores):
            raise ValueError("Reranker must return one finite score per candidate.")
        # Python's stable sort retains fused rank for tied reranker scores.
        reranked = tuple(sorted((Hit(unit, float(score)) for unit, score in zip(units, scores, strict=True)),
                                key=lambda hit: -hit.score))
        ranked = perf_counter()
        context = pack_evidence(reranked[:top_k], max_reference_tokens=max_reference_tokens)
        self._check_cancel(cancel_event)
        return RAGPreparation(context, ranking, reranked,
                              {"retrieve": retrieved - started, "rerank": ranked - retrieved,
                               "total": perf_counter() - started})

    def prepare(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                cancel_event: Event | None = None, source_ids: frozenset[str] | None = None) -> EvidenceContext:
        return self.prepare_detailed(query, top_k=top_k, max_reference_tokens=max_reference_tokens,
                                     cancel_event=cancel_event, source_ids=source_ids).context
