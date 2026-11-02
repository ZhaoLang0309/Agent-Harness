"""Single-pass stage attribution with synthetic rankings only."""

import importlib.util
import unittest
from unittest.mock import patch

from agent_harness.rag.hybrid import HybridKnowledge
from agent_harness.rag.schema import Hit
from test_gdut_diagnostics import DIAGNOSE, ROOT
from test_hybrid_knowledge import StubRetriever
from test_rag_retrieval import corpus


SPEC = importlib.util.spec_from_file_location("diagnose_hybrid", ROOT / "examples/diagnose_hybrid.py")
HYBRID = importlib.util.module_from_spec(SPEC)
with patch.dict("sys.modules", {"diagnose_gdut": DIAGNOSE}):
    SPEC.loader.exec_module(HYBRID)


class HybridDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.corpus = corpus()
        self.a, self.b, self.c, _ = self.corpus.evidence
        self.bm25 = StubRetriever(self.corpus, (Hit(self.a, 3), Hit(self.b, 2)))
        self.dense = StubRetriever(self.corpus, (Hit(self.b, 0.9), Hit(self.c, 0.8)))
        self.knowledge = HybridKnowledge(self.corpus, self.bm25, self.dense, candidate_window=2)
        self.configuration = {"name": "rrf", "routes": {"bm25": 2, "bge-m3": 2}}
        self.case = DIAGNOSE.QueryCase(id="synthetic", question="Unchanged query", kind="paraphrase",
                                      required=[["S1", self.a.location], ["S3", self.c.location]],
                                      note="Gold annotation must never be sent to retrieval.")
        self.protocol = {"top_k": 8, "reference_budget": 4000, "timing_rounds": 3}

    def observe(self, *, top_k=8, budget=4000):
        context, trace, seconds = HYBRID.prepare_once(
            self.knowledge, self.case.question, self.configuration, top_k=top_k, reference_budget=budget)
        return HYBRID.diagnose_preparation(self.corpus, self.case, context, trace,
                                          self.configuration["routes"], top_k=top_k), seconds

    def test_union_success_is_distinct_from_fused_cutoff_failure(self):
        row, seconds = self.observe(top_k=1)
        self.assertEqual(row["union_recall"], 1)
        self.assertTrue(row["union_complete"])
        self.assertFalse(row["complete_admission"])
        self.assertEqual([u["stage"] for u in row["required"]], ["below_fused_cutoff"] * 2)
        self.assertEqual(row["route_recall"], {"bm25": 0.5, "bge-m3": 0.5})
        self.assertEqual(row["candidate_overlap"], 1)
        self.assertGreaterEqual(seconds, 0)
        self.assertEqual(self.bm25.calls, [(self.case.question, 2)])
        self.assertEqual(self.dense.calls, [(self.case.question, 2)])

    def test_budget_omission_is_distinct_from_ranking_omission(self):
        row, _ = self.observe(budget=100)
        self.assertEqual([u["stage"] for u in row["required"]], ["budget_omitted", "admitted"])
        self.assertTrue(row["complete_at_k"]["8"])
        self.assertFalse(row["complete_admission"])

    def test_missing_union_evidence_is_not_misclassified_as_low_fused_rank(self):
        knowledge = HybridKnowledge(self.corpus, self.bm25, self.dense, candidate_window=1)
        config = {"name": "rrf", "routes": {"bm25": 1, "bge-m3": 1}}
        context, trace, _ = HYBRID.prepare_once(knowledge, self.case.question, config,
                                              top_k=8, reference_budget=4000)
        row = HYBRID.diagnose_preparation(self.corpus, self.case, context, trace,
                                         self.configuration["routes"], top_k=8)
        self.assertEqual(row["union_recall"], 0.5)
        self.assertEqual(row["required"][1]["stage"], "not_in_candidate_union")
        self.assertIsNone(row["required"][1]["rank"])

    def test_single_route_keeps_raw_scores_without_fabricated_rrf_scores(self):
        config = {"name": "bm25", "routes": {"bm25": 8}}
        context, trace, _ = HYBRID.prepare_once(self.bm25, "raw", config, top_k=8, reference_budget=4000)
        self.assertEqual(context.candidates[0].score, 3)
        self.assertIsNone(trace[0]["routes"]["bm25"]["rrf_score"])
        self.assertEqual(self.bm25.calls, [("raw", 8)])

    def test_unsupported_queries_have_no_answerable_recall_denominator(self):
        context, trace, _ = HYBRID.prepare_once(self.knowledge, "unknown", self.configuration,
                                              top_k=8, reference_budget=4000)
        case = DIAGNOSE.QueryCase(id="unknown", question="unknown", kind="unanswerable", required=[])
        row = HYBRID.diagnose_preparation(self.corpus, case, context, trace,
                                         self.configuration["routes"], top_k=8)
        self.assertIsNone(row["union_recall"])
        self.assertIsNone(row["complete_admission"])
        summary = HYBRID.summarize_stages([row], self.configuration["routes"])
        self.assertEqual(summary["answerable_cases"], 0)
        self.assertIsNone(summary["union_complete_rate"])

    def test_rounds_reuse_observations_instead_of_searching_for_diagnostics(self):
        rows, timings = HYBRID.measure_group(self.knowledge, self.corpus, [self.case],
                                             self.configuration, self.protocol)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(timings), 3)
        self.assertEqual(self.bm25.calls, [(self.case.question, 2)] * 3)
        self.assertEqual(self.dense.calls, [(self.case.question, 2)] * 3)

    def test_rank_or_admission_drift_between_rounds_is_an_error(self):
        calls = iter([(Hit(self.a, 3),), (Hit(self.c, 3),)])
        route = StubRetriever(self.corpus, handler=lambda query, top_k: next(calls))
        with self.assertRaisesRegex(RuntimeError, "changed.*round"):
            HYBRID.measure_group(route, self.corpus, [self.case],
                                  {"name": "bm25", "routes": {"bm25": 8}}, self.protocol)

    def test_route_failure_identifies_case_and_never_becomes_an_empty_result(self):
        def fail(query, top_k):
            raise OSError("backend unavailable")
        self.dense.handler = fail
        with self.assertRaisesRegex(RuntimeError, "synthetic") as raised:
            HYBRID.measure_group(self.knowledge, self.corpus, [self.case],
                                  self.configuration, self.protocol)
        self.assertIsInstance(raised.exception.__cause__, OSError)

    def test_invalid_gold_location_is_rejected_by_data_only_diagnosis(self):
        case = self.case.model_copy(update={"required": [["S1", "missing"]]})
        context, trace, _ = HYBRID.prepare_once(self.knowledge, "x", self.configuration,
                                              top_k=8, reference_budget=4000)
        with self.assertRaises(ValueError):
            HYBRID.diagnose_preparation(self.corpus, case, context, trace,
                                        self.configuration["routes"], top_k=8)
