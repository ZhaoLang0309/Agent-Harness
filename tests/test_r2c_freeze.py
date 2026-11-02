"""Validate R2c inputs without constructing a retriever or loading a model."""

from collections import Counter
import json
import unittest

from test_gdut_diagnostics import ROOT
from test_r2b_experiment import EXPERIMENT


class R2cFreezeTests(unittest.TestCase):
    def test_recipe_retains_budgets_and_predeclares_all_four_configurations(self):
        protocol = EXPERIMENT.read_freeze(ROOT / "tests/fixtures/r2c_freeze.json")
        baseline = json.loads((ROOT / "tests/fixtures/r2b_freeze.json").read_text())
        for key in ["model_repo", "model_revision", "gdut_fingerprint", "device", "dtype",
                    "threads", "document_batch_size", "query_batch_size", "top_k",
                    "reference_budget", "warmup_queries", "timing_rounds",
                    "peak_rss_limit_bytes", "p95_limit_seconds"]:
            self.assertEqual(protocol[key], baseline[key], key)
        self.assertEqual(protocol["configurations"], [
            {"name": "bm25", "routes": {"bm25": 8}},
            {"name": "bge-m3", "routes": {"bge-m3": 8}},
            {"name": "rrf-8", "routes": {"bm25": 8, "bge-m3": 8}},
            {"name": "rrf-16", "routes": {"bm25": 16, "bge-m3": 16}},
        ])
        self.assertEqual(protocol["rrf"]["rank_constant"], 60)
        self.assertEqual(protocol["rrf"]["route_weights"], {"bm25": 1, "bge-m3": 1})
        self.assertEqual(protocol["rrf"]["tie_breaker"], "corpus_order")
        self.assertEqual(protocol["warmup_scope"], "per_unique_corpus")
        self.assertEqual(protocol["interop_threads"], 1)

    def test_new_queries_are_distinct_and_related_variants_remain_grouped(self):
        root = ROOT / "tests/fixtures"
        development = EXPERIMENT.read_cases([root / name for name in [
            "gdut_cases.json", "gdut_r2_cases.json", "r2b_language_cases.json", "r2b_exact_cases.json"]])
        gdut = EXPERIMENT.read_cases([root / "r2c_gdut_cases.json"])
        exact = EXPERIMENT.read_cases([root / "r2c_exact_cases.json"])
        combined = EXPERIMENT.validate_cases(development + gdut + exact)
        self.assertEqual(len(combined), 68)
        self.assertEqual(len({case.question for case in combined}), 68)
        self.assertEqual(Counter(case.kind for case in gdut), {
            "paraphrase": 3, "cross_language": 3, "mixed_language": 2,
            "unanswerable": 1, "clarification": 1,
        })
        self.assertEqual(len(exact), 2)
        self.assertTrue(all(case.intent_family and case.note for case in gdut + exact))
        by_id = {case.id: case for case in gdut}
        self.assertEqual(by_id["R2C-CN01"].intent_family, by_id["R2C-MX02"].intent_family)
        self.assertEqual(by_id["R2C-CN02"].intent_family, by_id["R2C-MX01"].intent_family)
        old_families = {case.intent_family for case in development if case.intent_family}
        self.assertTrue(all(case.intent_family in old_families for case in exact))
        corpus = EXPERIMENT.exact_corpus(root / "r2b_exact_corpus.json")
        EXPERIMENT.check_labels(corpus, exact)

    def test_manifest_roles_counts_and_old_frozen_files_are_preserved(self):
        root = ROOT / "tests/fixtures"
        protocol = EXPERIMENT.read_freeze(root / "r2c_freeze.json")
        baseline = json.loads((root / "r2b_freeze.json").read_text())
        self.assertEqual(EXPERIMENT.file_hash(root / "r2b_freeze.json"),
                         "4d63878461a5c526f295e055b71d5eb90d8078d7fc91757450f435b882e9e3c0")
        for name, digest in baseline["case_files"].items():
            self.assertEqual(protocol["case_files"][name], digest)
        total = 0
        for group in protocol["groups"].values():
            cases = EXPERIMENT.read_cases([root / name for name in group["files"]])
            self.assertEqual(len(cases), group["queries"])
            self.assertEqual(sum(bool(case.required) for case in cases), group["answerable_queries"])
            self.assertIn(group["role"], {"development", "new_query_validation"})
            total += len(cases)
        self.assertEqual(total * protocol["timing_rounds"], 204)
        for corpus, warmup_ids in protocol["warmup_case_ids"].items():
            group = protocol["groups"][corpus + "_development"]
            known_ids = {case.id for case in EXPERIMENT.read_cases([root / name for name in group["files"]])}
            self.assertEqual(len(set(warmup_ids)), protocol["warmup_queries"])
            self.assertTrue(set(warmup_ids) <= known_ids)
