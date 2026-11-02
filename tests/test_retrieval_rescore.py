"""Saved-observation validation requires no retrieval or Ragas installation."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "examples"), *sys.path]):
    from rescore_retrieval import validate_report, verified_json, write_new


class RescoreTests(unittest.TestCase):
    def setUp(self):
        self.case = {"id": "q", "split": "development", "corpus": "toy", "question": "q?",
                     "kind": "reference", "intent_family": None, "required_evidence_ids": ["a"]}
        self.judgments = {"cases": {"q": self.case}, "corpora": {"toy": {
            "fingerprint": "fp", "units": [{"id": x, "source_id": "s", "location": x}
                                          for x in "abcdefghi"]}}}
        self.observed = {"id": "q", "question": "q?", "kind": "reference", "intent_family": None,
                         "required": [{"id": "a"}], "admitted_ids": ["a", "c"],
                         "omitted_ids": list("bdefgh"), "trace": [
            {"id": x, "source_id": "s", "location": x, "rank": rank}
            for rank, x in enumerate("abcdefghi", 1)]}
        self.report = {"status": "completed", "offline": True, "freeze_sha256": "hash",
                       "groups": {"development": {"corpus": "fp", "cases": [self.observed]}}}

    def test_three_stages_keep_union_selection_and_packing_separate(self):
        result = validate_report(self.report, self.judgments, "hash")
        self.assertEqual(result["q"]["candidate_union"], list("abcdefghi"))
        self.assertEqual(result["q"]["fused_top8"], list("abcdefgh"))
        self.assertEqual(result["q"]["admitted_context"], ["a", "c"])

    def test_rejects_invalid_observations(self):
        mutations = [lambda r: r.update(status="failed"),
                     lambda r: r.update(freeze_sha256="old"),
                     lambda r: r["groups"]["development"].update(corpus="old")]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                data = deepcopy(self.report)
                mutate(data)
                with self.assertRaises(ValueError):
                    validate_report(data, self.judgments, "hash")

    def test_rejects_bad_trace_labels_and_partition(self):
        mutations = [lambda c: c["trace"][0].update(id="unknown"),
                     lambda c: c["trace"][1].update(id="a"),
                     lambda c: c["trace"][0].update(rank=2),
                     lambda c: c["trace"][0].update(location="wrong"),
                     lambda c: c.update(question="changed"),
                     lambda c: c.update(required=[{"id": "b"}]),
                     lambda c: c.update(admitted_ids=["c", "a"]),
                     lambda c: c.update(omitted_ids=[])]
        for mutate in mutations:
            data = deepcopy(self.report)
            mutate(data["groups"]["development"]["cases"][0])
            with self.subTest(data=data), self.assertRaises(ValueError):
                validate_report(data, self.judgments, "hash")

    def test_rejects_duplicate_or_missing_cases(self):
        for cases in ([], [self.observed, self.observed]):
            data = deepcopy(self.report)
            data["groups"]["development"]["cases"] = cases
            with self.assertRaises(ValueError):
                validate_report(data, self.judgments, "hash")

    def test_hash_checked_before_json_parsing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            path.write_text("not JSON", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                verified_json(path, "0" * 64)

    def test_atomic_output_does_not_overwrite_or_leave_nonfinite_json(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new.json"
            write_new(path, {"value": 1})
            original = path.read_bytes()
            with self.assertRaises(FileExistsError):
                write_new(path, {"value": 2})
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                write_new(Path(directory) / "invalid.json", {"value": float("nan")})
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["new.json"])


if __name__ == "__main__":
    unittest.main()
