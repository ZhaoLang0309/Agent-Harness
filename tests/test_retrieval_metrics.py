"""Metric contracts and judgment validation without the optional Ragas stack."""

import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from test_gdut_diagnostics import ROOT

with patch.object(sys, "path", [str(ROOT / "examples"), *sys.path]):
    import retrieval_judgments as JUDGMENTS
    import retrieval_metrics as METRICS


def sample_data():
    ids = ["a", "b", "c", "d"]
    return {"version": 1, "review": {"reviewer": "test"},
            "corpora": {"test": {"fingerprint": "test", "reviewed_evidence_ids": ids,
                         "units": [{"id": value} for value in ids]}},
            "cases": [{"id": "Q1", "corpus": "test", "split": "test", "question": "question",
                       "kind": "reference", "intent_family": "test", "status": "answerable",
                       "required_evidence_ids": ["a", "b"], "review_scope": "entire_corpus",
                       "grades": {"a": 2, "b": 2, "c": 1}, "other_reviewed_grade": 0,
                       "unjudged_evidence_ids": [], "rationale": "Synthetic relevance labels."}]}


class SetScorer:
    """Unit-test oracle; real Ragas is exercised by a separate integration check."""
    async def precision(self, predicted, reference):
        return len(set(predicted) & set(reference)) / len(predicted) if predicted else None

    async def recall(self, predicted, reference):
        return len(set(predicted) & set(reference)) / len(reference) if reference else None


class JudgmentTests(unittest.TestCase):
    def test_complete_review_expands_explicit_zero_without_erasing_unjudged(self):
        data = sample_data()
        data["cases"][0]["grades"].pop("c")
        data["cases"][0]["unjudged_evidence_ids"] = ["c"]
        result = JUDGMENTS.validate_judgments(data)["cases"]["Q1"]
        self.assertEqual(result["all_grades"], {"a": 2, "b": 2, "c": None, "d": 0})

    def test_missing_explicit_review_scope_or_default_is_not_assumed_irrelevant(self):
        for key in ["review_scope", "other_reviewed_grade"]:
            data = sample_data()
            del data["cases"][0][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                JUDGMENTS.validate_judgments(data)

    def test_invalid_or_unknown_grade_and_conflicting_unjudged_are_rejected(self):
        for grade in [True, 3, -1, "2"]:
            data = sample_data()
            data["cases"][0]["grades"]["a"] = grade
            with self.subTest(grade=grade), self.assertRaises(ValueError):
                JUDGMENTS.validate_judgments(data)
        for field, value in [("unjudged_evidence_ids", ["a"]), ("required_evidence_ids", ["d"]),
                             ("required_evidence_ids", ["a", "a"]), ("grades", {"unknown": 2})]:
            data = sample_data()
            data["cases"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                JUDGMENTS.validate_judgments(data)

    def test_duplicate_case_and_catalog_ids_are_rejected(self):
        data = sample_data()
        data["cases"].append(copy.deepcopy(data["cases"][0]))
        with self.assertRaises(ValueError):
            JUDGMENTS.validate_judgments(data)
        data = sample_data()
        data["corpora"]["test"]["reviewed_evidence_ids"].append("a")
        with self.assertRaises(ValueError):
            JUDGMENTS.validate_judgments(data)

    def test_versioned_real_annotations_cover_all_cases_and_keep_required_ids(self):
        root = ROOT / "tests/fixtures"
        data = json.loads((root / "rag_relevance_v1.json").read_text())
        labels = JUDGMENTS.validate_judgments(data)
        contract = json.loads((root / "rag_eval_contract_v1.json").read_text())
        self.assertEqual(hashlib.sha256((root / "rag_relevance_v1.json").read_bytes()).hexdigest(),
                         contract["judgments_sha256"])
        self.assertEqual(len(labels["cases"]), 68)
        answerable = [case for case in labels["cases"].values() if case["status"] == "answerable"]
        self.assertEqual(len(answerable), 59)
        self.assertEqual(sum(len(case["all_grades"]) for case in answerable), 1653)
        self.assertTrue(all(None not in case["all_grades"].values() for case in answerable))


class MetricTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.case = JUDGMENTS.validate_judgments(sample_data())["cases"]["Q1"]
        self.scorer = SetScorer()

    async def score(self, ids, stage="fused_top8", case=None):
        return await METRICS.score_stage(ids, case or self.case, stage, self.scorer, cutoff=8)

    async def test_required_recall_relevant_recall_and_complete_success_are_distinct(self):
        row = await self.score(["a", "c"])
        self.assertEqual(row["metrics"]["id_context_precision"], 1)
        self.assertEqual(row["metrics"]["required_id_recall"], 0.5)
        self.assertAlmostEqual(row["metrics"]["relevant_id_recall"], 2 / 3)
        self.assertEqual(row["metrics"]["required_complete"], 0)

    async def test_id_precision_is_order_insensitive_but_ndcg_and_mrr_are_not(self):
        good, bad = await self.score(["a", "d"]), await self.score(["d", "a"])
        self.assertEqual(good["metrics"]["id_context_precision"], bad["metrics"]["id_context_precision"])
        self.assertGreater(good["metrics"]["ndcg_at_8"], bad["metrics"]["ndcg_at_8"])
        self.assertEqual(good["metrics"]["required_mrr_at_8"], 1)
        self.assertEqual(bad["metrics"]["required_mrr_at_8"], 0.5)

    async def test_union_has_no_fabricated_ranking_metric(self):
        row = await self.score(["a", "b", "c", "d"], "candidate_union")
        self.assertEqual(row["metrics"]["required_id_recall"], 1)
        self.assertEqual(row["metrics"]["id_context_precision"], 0.75)
        self.assertIsNone(row["metrics"]["ndcg_at_8"])
        self.assertEqual(row["reasons"]["ndcg_at_8"], "unordered_candidate_union")

    async def test_empty_predictions_keep_zero_recall_and_explicit_precision_na(self):
        row = await self.score([])
        self.assertIsNone(row["metrics"]["id_context_precision"])
        self.assertEqual(row["reasons"]["id_context_precision"], "empty_predictions")
        self.assertEqual(row["metrics"]["required_id_recall"], 0)
        self.assertEqual(row["metrics"]["ndcg_at_8"], 0)

    async def test_non_answerable_reference_is_not_perfect_or_zero(self):
        data = sample_data()
        data["cases"][0].update(status="not_applicable", required_evidence_ids=[], grades={},
                                  other_reviewed_grade=None, unjudged_evidence_ids=["a", "b", "c", "d"])
        case = JUDGMENTS.validate_judgments(data)["cases"]["Q1"]
        row = await self.score(["d"], case=case)
        self.assertTrue(all(value is None for value in row["metrics"].values()))
        self.assertTrue(all(reason == "non_answerable_reference" for reason in row["reasons"].values()))

    async def test_unjudged_is_never_silently_negative(self):
        data = sample_data()
        data["cases"][0]["grades"].pop("c")
        data["cases"][0]["unjudged_evidence_ids"] = ["c"]
        case = JUDGMENTS.validate_judgments(data)["cases"]["Q1"]
        row = await self.score(["a", "c"], case=case)
        self.assertIsNone(row["metrics"]["id_context_precision"])
        self.assertIsNone(row["metrics"]["relevant_id_recall"])
        self.assertIsNone(row["metrics"]["ndcg_at_8"])
        self.assertEqual(row["metrics"]["required_id_recall"], 0.5)
        judged_only = await self.score(["a"], case=case)
        self.assertEqual(judged_only["metrics"]["id_context_precision"], 1)

    async def test_duplicate_unknown_and_unrecognized_stage_are_errors(self):
        for ids, stage in [(["a", "a"], "fused_top8"), (["missing"], "fused_top8"), (["a"], "other")]:
            with self.subTest(ids=ids, stage=stage), self.assertRaises(ValueError):
                await self.score(ids, stage)

    async def test_macro_reports_denominators_instead_of_hiding_empty_results(self):
        rows = [await self.score(["a"]), await self.score([])]
        macro = METRICS.aggregate(rows)
        self.assertEqual(macro["id_context_precision"]["mean"], 1)
        self.assertEqual(macro["id_context_precision"]["numeric_cases"], 1)
        self.assertEqual(macro["id_context_precision"]["eligible_cases"], 2)
        self.assertEqual(macro["id_context_precision"]["na_reasons"], {"empty_predictions": 1})
        self.assertEqual(macro["required_id_recall"]["numeric_cases"], 2)
        self.assertEqual(macro["required_id_recall"]["mean"], 0.25)
