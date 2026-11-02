"""The baseline composes retrieval, full-pool reranking and whole-unit packing."""

from threading import Event
import unittest

from agent_harness.rag.pipeline import RAGPipeline
from agent_harness.rag.schema import Hit
from test_rag_retrieval import corpus


class Route:
    def __init__(self, data, order):
        self.corpus, self.order = data, order

    def search(self, query, *, top_k):
        return tuple(Hit(self.corpus.evidence[n], 1 / (rank + 1))
                     for rank, n in enumerate(self.order[:top_k]))


class Ranker:
    def __init__(self):
        self.seen = []

    def score(self, query, units, *, cancel_event=None):
        self.seen = [unit.id for unit in units]
        return [float(n) for n in range(len(units))]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.data = corpus()
        self.ranker = Ranker()
        self.pipeline = RAGPipeline(self.data, Route(self.data, [0, 1]), Route(self.data, [1, 0]), self.ranker)

    def test_reranks_full_union_before_cutoff(self):
        result = self.pipeline.prepare_detailed("VPN", top_k=1)
        self.assertEqual(len(self.ranker.seen), 2)
        self.assertEqual(result.context.candidates[0].evidence.id, self.ranker.seen[-1])
        self.assertEqual(len(result.ranking), 2)
        self.assertEqual(len(result.reranked), 2)
        self.assertTrue(result.context.admitted)

    def test_empty_union_stays_empty(self):
        empty = Route(self.data, [])
        result = RAGPipeline(self.data, empty, empty, self.ranker).prepare("unknown")
        self.assertEqual(result.admitted, ())
        self.assertEqual(self.ranker.seen, [])

    def test_rejects_partial_or_nonfinite_scores(self):
        for scores in ([1.0], [0.0, float("nan")], [0.0, True]):
            self.ranker.score = lambda *a, **kw: scores
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                self.pipeline.prepare("VPN")

    def test_cancellation_is_not_an_empty_or_successful_result(self):
        signal = Event()
        signal.set()
        with self.assertRaises(InterruptedError):
            self.pipeline.prepare("VPN", cancel_event=signal)

    def test_cancel_during_scoring_does_not_publish_a_result(self):
        signal = Event()
        def score(*args, **kwargs):
            signal.set()
            return [1.0, 2.0]
        self.ranker.score = score
        with self.assertRaises(InterruptedError):
            self.pipeline.prepare("VPN", cancel_event=signal)

    def test_equal_scores_keep_fused_order(self):
        self.ranker.score = lambda *a, **kw: [1.0, 1.0]
        result = self.pipeline.prepare_detailed("VPN")
        self.assertEqual([h.evidence.id for h in result.reranked],
                         [r.hit.evidence.id for r in result.ranking])
