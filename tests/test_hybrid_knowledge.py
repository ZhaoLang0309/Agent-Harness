"""Retriever composition with controllable substitutes and no model execution."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.hybrid import HybridKnowledge, fuse_rankings
from agent_harness.rag.schema import Corpus, Hit
from test_rag_retrieval import corpus


class StubRetriever:
    def __init__(self, source, hits=(), handler=None):
        self.corpus = source
        self.hits = hits
        self.handler = handler
        self.calls = []

    def search(self, query, *, top_k=8):
        self.calls.append((query, top_k))
        return self.handler(query, top_k) if self.handler else self.hits[:top_k]


class HybridKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.corpus = corpus()
        self.a, self.b, self.c, self.d = self.corpus.evidence
        self.bm25 = StubRetriever(self.corpus, (Hit(self.a, 3), Hit(self.b, 2)))
        self.dense = StubRetriever(self.corpus, (Hit(self.b, 0.9), Hit(self.c, 0.8)))
        self.knowledge = HybridKnowledge(self.corpus, bm25=self.bm25, dense=self.dense)

    def test_detailed_preparation_preserves_full_trace_after_final_cutoff(self):
        query = "  Keep AuthX and authx distinct!  "
        result = self.knowledge.prepare_detailed(query, top_k=1)
        self.assertIsInstance(result.context, EvidenceContext)
        self.assertEqual(result.context.admitted, (self.b,))
        self.assertEqual([row.hit.evidence.id for row in result.ranking], [self.b.id, self.a.id, self.c.id])
        self.assertEqual(len(result.ranking[0].contributions), 2)
        self.assertEqual(self.bm25.calls, [(query, 16)])
        self.assertEqual(self.dense.calls, [(query, 16)])

    def test_search_and_prepare_reuse_the_existing_hit_and_context_contracts(self):
        hits = self.knowledge.search("synthetic request", top_k=2)
        context = self.knowledge.prepare("synthetic request", top_k=2)
        self.assertEqual(context.candidates, hits)
        self.assertEqual(context.admitted, (self.b, self.a))
        self.assertEqual(len(set(unit.id for unit in context.admitted)), 2)
        self.assertEqual(context.citations(f"Supported [{self.b.id}]")["unknown"], [])

    def test_existing_bm25_and_dense_classes_compose_with_a_substitute_encoder(self):
        import numpy as np

        from agent_harness.rag.dense import DenseKnowledge
        from agent_harness.rag.retrieval import LocalKnowledge

        encoder = Mock()
        encoder.encode.side_effect = [np.eye(4, dtype=np.float32), np.array([[0, 0, 0, 1]], dtype=np.float32)]
        knowledge = HybridKnowledge(self.corpus, bm25=LocalKnowledge(self.corpus),
                                    dense=DenseKnowledge(self.corpus, encoder))
        result = knowledge.prepare_detailed("服务器申请材料")
        self.assertEqual(result.context.admitted[0], self.d)
        self.assertEqual(len(result.ranking[0].contributions), 2)
        # One document-index encoding and one query encoding, not a second
        # query pass to obtain diagnostics after context preparation.
        self.assertEqual(encoder.encode.call_count, 2)

    def test_route_window_does_not_expand_when_more_final_hits_are_requested(self):
        knowledge = HybridKnowledge(self.corpus, bm25=self.bm25, dense=self.dense, candidate_window=1)
        hits = knowledge.search("synthetic request", top_k=100)
        self.assertEqual([hit.evidence.id for hit in hits], [self.a.id, self.b.id])
        self.assertEqual(self.bm25.calls, [("synthetic request", 1)])
        self.assertEqual(self.dense.calls, [("synthetic request", 1)])

    def test_context_budget_does_not_leak_omitted_evidence_into_references(self):
        result = self.knowledge.prepare_detailed("synthetic request", max_reference_tokens=100)
        self.assertEqual(result.context.admitted, (self.c,))
        self.assertEqual(result.context.omitted, (self.b.id, self.a.id))
        self.assertEqual(len(result.ranking), 3)
        self.assertNotIn(self.b.id, result.context.reference_text)
        self.assertNotIn(self.a.id, result.context.reference_text)
        self.assertIn(self.c.id, result.context.reference_text)

    def test_successfully_empty_routes_are_not_errors(self):
        self.bm25.hits = ()
        result = self.knowledge.prepare_detailed("synthetic request")
        self.assertEqual(result.context.admitted, (self.b, self.c))
        self.assertTrue(all(len(row.contributions) == 1 for row in result.ranking))
        self.dense.hits = ()
        empty = self.knowledge.prepare_detailed("another request")
        self.assertEqual(empty.ranking, ())
        self.assertEqual(empty.context.candidates, ())
        self.assertEqual(empty.context.admitted, ())

    def test_same_fingerprint_does_not_allow_different_content_or_unit_order(self):
        for source in [Corpus("different", self.corpus.evidence),
                       Corpus(self.corpus.fingerprint, tuple(reversed(self.corpus.evidence))),
                       Corpus(self.corpus.fingerprint, (self.a.model_copy(update={"text": "Changed"}),))]:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "corpus"):
                HybridKnowledge(self.corpus, bm25=self.bm25, dense=StubRetriever(source))

    def test_empty_corpus_is_rejected_before_any_query(self):
        empty = Corpus("empty", ())
        with self.assertRaisesRegex(ValueError, "empty"):
            HybridKnowledge(empty, bm25=StubRetriever(empty), dense=StubRetriever(empty))

    def test_equal_corpus_copies_are_accepted_without_identity_aliases(self):
        copied = Corpus(self.corpus.fingerprint, tuple(unit.model_copy() for unit in self.corpus.evidence))
        knowledge = HybridKnowledge(self.corpus, bm25=StubRetriever(copied, (Hit(copied.evidence[0], 2),)),
                                    dense=StubRetriever(copied))
        result = knowledge.prepare("synthetic request")
        self.assertEqual(result.admitted, (self.a,))
        self.assertIs(result.admitted[0], self.a)

    def test_corpus_is_rechecked_if_a_child_changes_after_construction(self):
        self.dense.corpus = Corpus("changed", self.corpus.evidence)
        with self.assertRaisesRegex(ValueError, "corpus"):
            self.knowledge.prepare("synthetic request")
        self.assertEqual(self.bm25.calls, [])
        self.assertEqual(self.dense.calls, [])

    def test_child_corpus_change_during_search_aborts_subsequent_stages(self):
        def change(query, top_k):
            self.bm25.corpus = Corpus("changed", self.corpus.evidence)
            return (Hit(self.a, 2),)
        self.bm25.handler = change
        with self.assertRaisesRegex(ValueError, "corpus"):
            self.knowledge.prepare("synthetic request")
        self.assertEqual(self.dense.calls, [])

    def test_excess_route_output_is_rejected_instead_of_changing_frozen_window(self):
        self.bm25.handler = lambda query, top_k: (Hit(self.a, 2), Hit(self.b, 1))
        knowledge = HybridKnowledge(self.corpus, bm25=self.bm25, dense=self.dense, candidate_window=1)
        with self.assertRaisesRegex(ValueError, "window"):
            knowledge.prepare("synthetic request")
        self.assertEqual(self.dense.calls, [])

    def test_route_errors_propagate_without_fallback_or_stale_success(self):
        previous = self.knowledge.prepare_detailed("successful request")
        for name in ["bm25", "dense"]:
            error = OSError(f"{name} unavailable")
            route = getattr(self, name)
            def fail(query, top_k):
                raise error
            route.handler = fail
            before = len(self.dense.calls)
            with self.subTest(route=name), self.assertRaises(OSError) as raised:
                self.knowledge.prepare_detailed("failing request")
            self.assertIs(raised.exception, error)
            if name == "bm25":
                self.assertEqual(len(self.dense.calls), before)
            route.handler = None
        self.assertEqual(previous.context.admitted, (self.b, self.a, self.c))

    def test_pre_cancel_does_not_call_either_route(self):
        event = Event()
        event.set()
        with self.assertRaises(InterruptedError):
            self.knowledge.prepare("synthetic request", cancel_event=event)
        self.assertEqual(self.bm25.calls, [])
        self.assertEqual(self.dense.calls, [])

    def test_cancel_after_bm25_prevents_dense_search(self):
        event = Event()
        def cancel(query, top_k):
            event.set()
            return (Hit(self.a, 2),)
        self.bm25.handler = cancel
        with self.assertRaises(InterruptedError):
            self.knowledge.prepare("synthetic request", cancel_event=event)
        self.assertEqual(self.dense.calls, [])

    def test_cancel_after_dense_prevents_fusing_invalid_returned_evidence(self):
        event = Event()
        def cancel(query, top_k):
            event.set()
            return (Hit(self.a.model_copy(update={"version": "foreign"}), 0.8),)
        self.dense.handler = cancel
        with self.assertRaises(InterruptedError):
            self.knowledge.prepare("synthetic request", cancel_event=event)

    def test_cancel_during_fusion_is_observed_before_packing_success(self):
        event = Event()
        def cancel(*args, **kwargs):
            result = fuse_rankings(*args, **kwargs)
            event.set()
            return result
        with patch("agent_harness.rag.hybrid.fuse_rankings", side_effect=cancel):
            with self.assertRaises(InterruptedError):
                self.knowledge.prepare("synthetic request", cancel_event=event)

    def test_cancel_during_final_packing_does_not_publish_partial_success(self):
        event = Event()
        def cancel(hits, **kwargs):
            result = pack_evidence(hits, **kwargs)
            if hits:
                event.set()
            return result
        with patch("agent_harness.rag.hybrid.pack_evidence", side_effect=cancel):
            with self.assertRaises(InterruptedError):
                self.knowledge.prepare("synthetic request", cancel_event=event)

    def test_cancel_at_preparation_boundary_skips_final_packing(self):
        event = Event()
        ranking = fuse_rankings(self.corpus, {"bm25": self.bm25.hits})
        def cancel(*args, **kwargs):
            event.set()
            return ranking
        def pack(hits, **kwargs):
            if hits:
                self.fail("Final packing started after cancellation.")
            return pack_evidence(hits, **kwargs)
        with patch.object(HybridKnowledge, "search_detailed", side_effect=cancel), \
                patch("agent_harness.rag.hybrid.pack_evidence", side_effect=pack):
            with self.assertRaises(InterruptedError):
                self.knowledge.prepare("synthetic request", cancel_event=event)

    def test_invalid_query_limits_and_too_small_budget_skip_expensive_routes(self):
        for kwargs in [{"query": "  "}, {"query": "x", "top_k": 0},
                       {"query": "x", "top_k": True}, {"query": "x", "max_reference_tokens": 0},
                       {"query": "x", "max_reference_tokens": 1}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.knowledge.prepare(**kwargs)
        self.assertEqual(self.bm25.calls, [])
        self.assertEqual(self.dense.calls, [])

    def test_configuration_uses_shared_validation_and_cannot_be_reassigned(self):
        for kwargs in [{"candidate_window": 0}, {"candidate_window": True}, {"rank_constant": 0}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                HybridKnowledge(self.corpus, bm25=self.bm25, dense=self.dense, **kwargs)
        with self.assertRaises(FrozenInstanceError):
            setattr(self.knowledge, "candidate_window", 99)

    def test_overlapping_calls_keep_context_and_ranking_local_to_each_request(self):
        gate = Barrier(2)
        def overlap(query, top_k):
            gate.wait(timeout=3)
            return (Hit(self.a if query == "first" else self.d, 2),)
        self.bm25.handler = overlap
        self.dense.handler = lambda query, top_k: (Hit(self.a if query == "first" else self.d, 0.8),)
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.knowledge.prepare_detailed, "first")
            second = executor.submit(self.knowledge.prepare_detailed, "second")
            results = [first.result(timeout=5), second.result(timeout=5)]
        for result, unit in zip(results, [self.a, self.d]):
            self.assertEqual(result.context.admitted, (unit,))
            self.assertEqual(result.ranking[0].hit.evidence, unit)
            self.assertEqual(len(result.ranking[0].contributions), 2)

    def test_one_request_cancellation_does_not_cancel_an_overlapping_request(self):
        gate, event = Barrier(2), Event()
        def overlap(query, top_k):
            gate.wait(timeout=3)
            if query == "cancel":
                event.set()
            return (Hit(self.a, 2),)
        self.bm25.handler = overlap
        with ThreadPoolExecutor(max_workers=2) as executor:
            stopped = executor.submit(self.knowledge.prepare_detailed, "cancel", cancel_event=event)
            active = executor.submit(self.knowledge.prepare_detailed, "continue")
            with self.assertRaises(InterruptedError):
                stopped.result(timeout=5)
            result = active.result(timeout=5)
        self.assertTrue(result.context.admitted)
        self.assertEqual([query for query, _ in self.dense.calls], ["continue"])
