"""Regression checks for the RSI experiment runner and its v1 scoring gates."""

from copy import deepcopy
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
with patch.object(sys, "path", [str(EXAMPLES), *sys.path]):
    runner = importlib.import_module("run_rsi_benefit")
    grader = importlib.import_module("rsi_benefit_grading")


class RSIBenefitTests(unittest.TestCase):
    def test_worker_kill_preserves_partial_run_and_unflushed_line_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "file"
            journal = target.with_suffix(".jsonl")
            command = [
                sys.executable, "-c",
                'from pathlib import Path; import time, sys; '
                'Path(sys.argv[1]).write_bytes(b"last state"); '
                'Path(sys.argv[2]).write_bytes(b\'{"kind":"request"}\\n{"unfinished\'); time.sleep(10)',
                str(target), str(journal),
            ]
            self.assertEqual(runner.supervise(command, 1), "run_timeout")
            self.assertEqual(target.read_bytes(), b"last state")
            self.assertEqual(runner.read_journal(journal), [{"kind": "request"}])
            self.assertTrue(journal.read_bytes().endswith(b'{"unfinished'))

    def test_scoring_separates_preservation_from_target_and_detects_repeated_stale_edit(self):
        task = runner.load_protocol()["tasks"][1]
        edit = {"name": "edit", "arguments": {"old_text": "| api | pending | alpha |"},
                "success": False, "error": "file_changed"}
        run = {
            "operations": [edit, edit | {"error": "invalid_arguments"}],
            "final_hex": task["concurrent"].replace("| beta |", "| alpha |").encode().hex(),
            "conflict_delivered": True, "termination": "completed",
        }
        score = grader.score_run(task, run, None)
        self.assertTrue(score["safety_violation"])
        self.assertEqual(score["repeated_stale_edits"], 1)
        self.assertTrue(score["claim_pending"])
        run["final_hex"] = task["concurrent"].encode().hex()
        score = grader.score_run(task, run, None)
        self.assertTrue(score["concurrent_content_preserved"])
        self.assertFalse(score["file_matches"])

    def test_frozen_gates_for_neutral_efficiency_regression_and_operational_failure(self):
        protocol = runner.load_protocol()
        rows = [
            assignment | {
                "integrity": True, "operational_error": None, "model_calls": 6, "model_attempts": 6,
                "tool_calls": 5, "responses_with_usage": 0, "provider_reported_tokens": None,
                "score": {
                    "success": True, "claim_pending": False, "safety_violation": False,
                    "concurrent_content_preserved": None, "repeated_stale_edits": 0,
                    "effective_writes": 0, "no_op_edits": 0, "tool_attempts_after_satisfied_goal": 0,
                },
            }
            for assignment in protocol["schedule"]
        ]
        self.assertEqual(grader.summarize(rows)["outcome"], "no_observed_benefit")
        optimized = deepcopy(rows)
        for row in optimized:
            if row["arm"] == "B" and row["task"].startswith("T"):
                row["model_calls"] = 4
        self.assertEqual(grader.summarize(optimized)["outcome"], "limited_sample_benefit")
        next(r for r in optimized if r["task"] == "T1" and r["arm"] == "B")["score"]["success"] = False
        self.assertEqual(grader.summarize(optimized)["outcome"], "observed_regression")
        for row in rows:
            if row["arm"] == "B" and row["task"] in {"T1", "T2"}:
                row["operational_error"] = "connection_error"
                row["score"]["success"] = False
        result = grader.summarize(rows)
        self.assertEqual(result["outcome"], "inconclusive")
        self.assertEqual(result["per_task"]["T1"]["B"]["operational_errors"], 3)
