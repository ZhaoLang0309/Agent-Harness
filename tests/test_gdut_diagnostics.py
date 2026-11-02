"""Stage attribution and metric denominators for a focused development report."""

import importlib.util
from pathlib import Path
import unittest

from agent_harness.rag.context import pack_evidence
from agent_harness.rag.schema import Hit
from test_rag_retrieval import corpus


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("diagnose_gdut", ROOT / "examples/diagnose_gdut.py")
DIAGNOSE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DIAGNOSE)


class StubKnowledge:
    def __init__(self, hits, context):
        self.corpus = corpus()
        self.hits, self.context = hits, context

    def search(self, query, *, top_k):
        return self.hits[:top_k]

    def prepare(self, query, *, top_k, max_reference_tokens):
        return self.context

    def tokens(self, text):
        return text.split()


class DiagnosticTests(unittest.TestCase):
    def case(self, **updates):
        values = {"id": "T", "question": "VPN", "required": [["S1", "误删令牌"], ["S2", "首次绑定"]]}
        return DIAGNOSE.QueryCase.model_validate(values | updates)

    def test_metrics_require_every_supporting_unit(self):
        hits = tuple(Hit(u, 4 - i) for i, u in enumerate(corpus().evidence))
        row = DIAGNOSE.diagnose_case(StubKnowledge(hits, pack_evidence(hits[:1], max_reference_tokens=4000)), self.case(), top_k=1)
        self.assertEqual(row["recall_at_k"]["1"], 0.5)
        self.assertFalse(row["complete_at_k"]["1"])
        self.assertTrue(row["complete_at_k"]["3"])
        self.assertEqual(row["required"][1]["stage"], "below_cutoff")

    def test_zero_score_is_not_a_cutoff_or_budget_failure(self):
        empty = pack_evidence((), max_reference_tokens=4000)
        row = DIAGNOSE.diagnose_case(StubKnowledge((), empty), self.case(), top_k=8)
        self.assertTrue(all(item["stage"] == "no_positive_match" for item in row["required"]))

    def test_retrieved_but_omitted_is_budget_failure(self):
        hits = tuple(Hit(u, 4 - i) for i, u in enumerate(corpus().evidence))
        tiny = pack_evidence(hits, max_reference_tokens=100)
        row = DIAGNOSE.diagnose_case(StubKnowledge(hits, tiny), self.case(), top_k=8)
        self.assertTrue(all(item["stage"] == "budget_omitted" for item in row["required"]))

    def test_non_answerable_cases_do_not_inflate_recall(self):
        empty = pack_evidence((), max_reference_tokens=4000)
        knowledge = StubKnowledge((), empty)
        yes = DIAGNOSE.diagnose_case(knowledge, self.case(), top_k=8)
        no = DIAGNOSE.diagnose_case(knowledge, self.case(id="N", kind="unanswerable", required=[]), top_k=8)
        summary = DIAGNOSE.summarize([yes, no])
        self.assertEqual(summary["answerable_cases"], 1)
        self.assertEqual(summary["non_answerable_cases"], 1)
        self.assertEqual(summary["mean_recall_at_k"]["8"], 0)
        self.assertIsNone(no["complete_admission"])

    def test_invalid_gold_location_fails_before_scoring(self):
        empty = pack_evidence((), max_reference_tokens=4000)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            DIAGNOSE.diagnose_case(StubKnowledge((), empty), self.case(required=[["missing", "missing"]]), top_k=8)

    def test_empty_and_duplicate_manifests_are_rejected(self):
        with self.assertRaises(ValueError):
            DIAGNOSE.validate_cases([])
        with self.assertRaises(ValueError):
            DIAGNOSE.validate_cases([self.case(), self.case()])
