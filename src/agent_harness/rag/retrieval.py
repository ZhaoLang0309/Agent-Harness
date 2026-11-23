"""One immutable corpus and a real BM25S index with matching Chinese tokenization."""

import logging
import re
from threading import Event, Lock
import unicodedata

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.schema import Corpus, Hit
from agent_harness.validation import require_nonblank_string, require_positive_integer


class LocalKnowledge:
    def __init__(self, corpus: Corpus):
        import bm25s
        import jieba

        if not corpus.evidence:
            raise ValueError("Knowledge corpus is empty.")
        self.corpus = corpus
        jieba.setLogLevel(logging.WARNING)
        self._tokenizer = jieba.Tokenizer()
        self._lock = Lock()
        self._index = bm25s.BM25(method="lucene", k1=1.5, b=0.75)
        texts = [f"{u.title}\n{u.location}\n{u.text}" for u in corpus.evidence]
        self._index.index([self.tokens(text) for text in texts], show_progress=False)

    def tokens(self, text: str) -> list[str]:
        normalized = unicodedata.normalize("NFKC", text).lower()
        with self._lock:
            return [token for token in self._tokenizer.cut_for_search(normalized, HMM=False)
                    if re.search(r"\w", token)]

    def search(self, query: str, *, top_k: int = 8) -> tuple[Hit, ...]:
        require_nonblank_string(query, name="query")
        require_positive_integer(top_k, name="top_k")
        tokens = self.tokens(query)
        if not tokens:
            return ()
        scores = self._index.get_scores(tokens)
        ordered = sorted(range(len(scores)), key=lambda n: (-float(scores[n]), n))
        return tuple(Hit(self.corpus.evidence[n], float(scores[n]))
                     for n in ordered[:top_k] if scores[n] > 0)

    def prepare(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                cancel_event: Event | None = None, source_ids: frozenset[str] | None = None) -> EvidenceContext:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Knowledge retrieval cancelled.")
        hits = self.search(query, top_k=len(self.corpus.evidence) if source_ids is not None else top_k)
        if source_ids is not None:
            hits = tuple(hit for hit in hits if hit.evidence.source_id in source_ids)[:top_k]
        result = pack_evidence(hits, max_reference_tokens=max_reference_tokens)
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Knowledge retrieval cancelled.")
        return result
