"""Run explicitly in the pinned Ragas environment; never calls an LLM."""

import math
from pathlib import Path
import socket
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from rescore_retrieval import block_network
from retrieval_metrics import RagasIDScorer, score_stage

block_network()


class RagasIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_id_metric_contract(self):
        scorer = RagasIDScorer()
        self.assertEqual(await scorer.precision(["a", "c"], ["a", "b"]), 0.5)
        self.assertEqual(await scorer.recall(["a", "c"], ["a", "b"]), 0.5)
        self.assertIsNone(await scorer.precision([], ["a"]))
        self.assertIsNone(await scorer.recall(["a"], []))
        self.assertEqual(await scorer.recall([], ["a"]), 0)

    async def test_actual_stage_metrics_and_empty_policy(self):
        scorer = RagasIDScorer()
        case = {"status": "answerable", "required_evidence_ids": ["a", "b"],
                "all_grades": {"a": 2, "b": 2, "c": 1, "d": 0}}
        row = await score_stage(["a", "c"], case, "fused_top8", scorer)
        self.assertEqual(row["metrics"]["id_context_precision"], 1)
        self.assertAlmostEqual(row["metrics"]["relevant_id_recall"], 2 / 3)
        self.assertEqual(row["metrics"]["required_id_recall"], 0.5)
        self.assertAlmostEqual(row["metrics"]["ndcg_at_8"],
                               (3 + 1 / math.log2(3)) / (3 + 3 / math.log2(3) + 0.5))
        empty = await score_stage([], case, "admitted_context", scorer)
        self.assertIsNone(empty["metrics"]["id_context_precision"])
        self.assertEqual(empty["metrics"]["required_complete"], 0)
        with self.assertRaises(ValueError):
            await score_stage(["a", "a"], case, "fused_top8", scorer)

    async def test_network_guard_rejects_connection_before_io(self):
        with socket.socket() as connection:
            with self.assertRaisesRegex(RuntimeError, "Network access is forbidden"):
                connection.connect(("127.0.0.1", 9))


if __name__ == "__main__":
    unittest.main()
