"""Frozen experiment integrity and offline orchestration without real weights."""

import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_gdut_diagnostics import DIAGNOSE, ROOT


SPEC = importlib.util.spec_from_file_location("compare_bge_m3", ROOT / "examples/compare_bge_m3.py")
EXPERIMENT = importlib.util.module_from_spec(SPEC)
with patch.dict("sys.modules", {"diagnose_gdut": DIAGNOSE}):
    SPEC.loader.exec_module(EXPERIMENT)


class ExperimentTests(unittest.TestCase):
    def test_frozen_queries_have_separate_groups_and_no_duplicate_ids(self):
        protocol = EXPERIMENT.read_freeze(ROOT / "tests/fixtures/r2b_freeze.json")
        self.assertEqual(protocol["dtype"], "float32")
        exact = EXPERIMENT.exact_corpus(ROOT / "tests/fixtures/r2b_exact_corpus.json")
        cases = EXPERIMENT.read_cases([ROOT / "tests/fixtures/r2b_exact_cases.json"])
        self.assertEqual(len(exact.evidence), 12)
        self.assertEqual(len(cases), 12)
        EXPERIMENT.check_labels(exact, cases)
        self.assertTrue(all(case.confusable_sources for case in cases))

    def test_changed_freeze_file_is_rejected_before_inference(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cases.json").write_text("changed")
            freeze = {"case_files": {"cases.json": "0" * 64}}
            (root / "freeze.json").write_text(json.dumps(freeze))
            with self.assertRaisesRegex(ValueError, "hash"):
                EXPERIMENT.read_freeze(root / "freeze.json")

    def test_nearest_rank_percentile_has_a_defined_small_sample_rule(self):
        self.assertEqual(EXPERIMENT.percentile95([0.1, 0.2, 0.3, 0.4]), 0.4)

    def test_resource_gate_is_not_relaxed_for_good_quality(self):
        limits = {"peak_rss_limit_bytes": 100, "p95_limit_seconds": 0.5}
        self.assertFalse(EXPERIMENT.resource_gates(101, 0.1, limits)["passed"])
        self.assertFalse(EXPERIMENT.resource_gates(99, 0.51, limits)["passed"])
        self.assertTrue(EXPERIMENT.resource_gates(100, 0.5, limits)["passed"])

    def test_unknown_required_location_fails_validation(self):
        exact = EXPERIMENT.exact_corpus(ROOT / "tests/fixtures/r2b_exact_corpus.json")
        case = DIAGNOSE.QueryCase.model_validate({"id": "bad", "question": "Question", "required": [["X01", "missing"]]})
        with self.assertRaises(ValueError):
            EXPERIMENT.check_labels(exact, [case])

    def test_empty_or_forged_weight_manifest_cannot_claim_pinned_model(self):
        protocol = {"model_repo": "BAAI/bge-m3", "model_revision": "frozen"}
        with TemporaryDirectory() as directory:
            path = Path(directory)
            for files in [{}, {"pytorch_model.bin": {"sha256": "0" * 64}}]:
                (path / "artifact.json").write_text(json.dumps({"repo": "BAAI/bge-m3", "revision": "frozen", "files": files}))
                with self.assertRaisesRegex(ValueError, "official pinned weight"):
                    EXPERIMENT.verify_artifact(path, protocol)
