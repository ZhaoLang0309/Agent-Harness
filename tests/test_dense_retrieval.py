"""Dense adapter contracts without downloading or executing a model."""

from threading import Event
import unittest
from unittest.mock import Mock

import numpy as np

from agent_harness.rag.dense import DenseKnowledge, checked_vectors, validate_lengths
from test_rag_retrieval import corpus


class DenseTests(unittest.TestCase):
    def encoder(self):
        encoder = Mock()
        encoder.encode.side_effect = [np.eye(4, dtype=np.float32), np.array([[0, 0, 1, 0]], dtype=np.float32)]
        return encoder

    def test_true_cosine_ranking_and_whole_unit_admission(self):
        encoder = self.encoder()
        knowledge = DenseKnowledge(corpus(), encoder)
        result = knowledge.prepare("Mobile CAS login", top_k=2)
        self.assertEqual(result.admitted[0].source_id, "S3")
        self.assertEqual(result.candidates[0].score, 1)
        self.assertEqual(len(result.admitted), 2)
        self.assertIn("aTrust", result.reference_text)
        indexed = encoder.encode.call_args_list[0].args[0]
        self.assertIn("移动端", indexed[2])

    def test_negative_scores_are_not_filtered_as_if_bm25(self):
        encoder = self.encoder()
        encoder.encode.side_effect = [np.eye(4, dtype=np.float32), -np.ones((1, 4), dtype=np.float32)]
        knowledge = DenseKnowledge(corpus(), encoder)
        hits = knowledge.search("Unrelated", top_k=4)
        self.assertEqual(len(hits), 4)
        self.assertLess(hits[0].score, 0)

    def test_nan_zero_or_wrong_shape_is_rejected(self):
        for vector in [np.zeros((1, 4)), np.full((1, 4), np.nan), np.ones((2, 4)), np.ones(4)]:
            with self.subTest(shape=vector.shape), self.assertRaises(ValueError):
                checked_vectors(vector, rows=1, dimension=4)

    def test_pre_cancel_skips_query_encoding(self):
        encoder = self.encoder()
        knowledge = DenseKnowledge(corpus(), encoder)
        signal = Event()
        signal.set()
        with self.assertRaises(InterruptedError):
            knowledge.prepare("Question", cancel_event=signal)
        self.assertEqual(encoder.encode.call_count, 1)

    def test_length_check_includes_special_tokens_and_never_truncates(self):
        tokenizer = Mock(return_value={"input_ids": [[1, 2, 3], [1, 2, 3, 4, 5]]})
        with self.assertRaisesRegex(ValueError, "5.*4"):
            validate_lengths(tokenizer, ["short", "long"], maximum=4)
        self.assertFalse(tokenizer.call_args.kwargs["truncation"])
        self.assertTrue(tokenizer.call_args.kwargs["add_special_tokens"])
