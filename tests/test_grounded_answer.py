"""A valid JSON envelope cannot cite evidence outside the current request."""

import json
import unittest

from agent_harness.rag.answer import validate_answer
from test_rag_retrieval import corpus


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.units = corpus().evidence
        self.payload = {"status": "answered", "answer": "Use CAS.",
                        "citations": [self.units[0].id], "missing_information": []}

    def test_valid_answer_renders_with_its_citations(self):
        answer = validate_answer(json.dumps(self.payload), self.units)
        self.assertIn(f"[{self.units[0].id}]", answer.display())

    def test_rejects_invalid_json_unknown_or_missing_citations(self):
        for content in ("plain text", "```json\n{}\n```", json.dumps(self.payload | {"citations": []}),
                        json.dumps(self.payload | {"citations": ["Effffffffffffffff"]}),
                        json.dumps(self.payload | {"answer": "False [Effffffffffffffff]"}),
                        json.dumps(self.payload | {"extra": True})):
            with self.subTest(content=content), self.assertRaises(ValueError):
                validate_answer(content, self.units)

    def test_no_evidence_cannot_be_answered(self):
        with self.assertRaises(ValueError):
            validate_answer(json.dumps(self.payload), ())

    def test_insufficient_evidence_requires_a_concrete_gap(self):
        payload = {"status": "insufficient_evidence", "answer": "Cannot establish eligibility.",
                   "citations": [], "missing_information": ["The policy for personal servers."]}
        self.assertIn("Missing information", validate_answer(json.dumps(payload), ()).display())
        with self.assertRaises(ValueError):
            validate_answer(json.dumps(payload | {"missing_information": []}), ())
