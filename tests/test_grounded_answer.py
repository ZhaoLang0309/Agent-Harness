"""A valid JSON envelope cannot cite evidence outside the current request."""

import json
import unittest

from agent_harness.rag.answer import validate_final_answer
from agent_harness.rag.context import pack_evidence
from agent_harness.rag.conversation import KnowledgeAttempt
from agent_harness.rag.schema import Hit
from agent_harness.rag.versioned import VersionedKnowledge
from types import SimpleNamespace
from test_rag_retrieval import corpus


class AnswerTests(unittest.TestCase):
    def setUp(self):
        self.units = corpus().evidence
        source = VersionedKnowledge("test", SimpleNamespace(corpus=corpus()))
        self.attempt = KnowledgeAttempt(source, "required", None, attempted=True)
        self.attempt.evidence = pack_evidence(tuple(Hit(unit, 1.0) for unit in self.units),
                                              max_reference_tokens=4000)
        self.payload = {"basis": "knowledge", "status": "answered", "answer": "Use CAS.",
                        "citations": [self.units[0].id], "missing_information": []}

    def test_valid_answer_renders_with_its_citations(self):
        answer = validate_final_answer(json.dumps(self.payload), self.attempt)
        self.assertIn(f"[{self.units[0].id}]", answer.display())

    def test_rejects_invalid_json_unknown_or_missing_citations(self):
        for content in ("plain text", "```json\n{}\n```", json.dumps(self.payload | {"citations": []}),
                        json.dumps(self.payload | {"citations": ["Effffffffffffffff"]}),
                        json.dumps(self.payload | {"answer": "False [Effffffffffffffff]"}),
                        json.dumps(self.payload | {"extra": True})):
            with self.subTest(content=content), self.assertRaises(ValueError):
                validate_final_answer(content, self.attempt)

    def test_no_evidence_cannot_be_answered(self):
        self.attempt.evidence = None
        with self.assertRaises(ValueError):
            validate_final_answer(json.dumps(self.payload), self.attempt)

    def test_insufficient_evidence_requires_a_concrete_gap(self):
        payload = {"basis": "knowledge", "status": "insufficient_evidence", "answer": "Cannot establish eligibility.",
                   "citations": [], "missing_information": ["The policy for personal servers."]}
        self.assertIn("Missing information", validate_final_answer(json.dumps(payload), self.attempt).display())
        with self.assertRaises(ValueError):
            validate_final_answer(json.dumps(payload | {"missing_information": []}), self.attempt)

    def test_validation_failure_distinguishes_json_missing_fields_and_invalid_values(self):
        from agent_harness.rag.answer import AnswerValidationError

        cases = [
            ("   ", "invalid_json", "$", "invalid_json"),
            (chr(96) * 3 + "json\n{}\n" + chr(96) * 3, "invalid_json", "$", "invalid_json"),
            ('{"basis":', "invalid_json", "$", "invalid_json"),
            (json.dumps({key: value for key, value in self.payload.items() if key != "basis"}),
             "missing_fields", "basis", "missing"),
            (json.dumps(self.payload | {"answer": 42}), "invalid_field_values", "answer", "invalid_type"),
            (json.dumps(self.payload | {"basis": "private-secret"}),
             "invalid_field_values", "basis", "invalid_value"),
            (json.dumps(self.payload | {"private-secret": "private-secret"}),
             "invalid_field_values", "$", "extra_field"),
            (json.dumps(self.payload | {"missing_information": ["Unresolved"]}),
             "invalid_field_values", "missing_information", "unexpected_gap"),
            (json.dumps(self.payload | {"status": "insufficient_evidence", "missing_information": ["Unknown"]}),
             "invalid_field_values", "citations", "unexpected_citations"),
            (json.dumps(self.payload | {"status": "insufficient_evidence", "citations": []}),
             "invalid_field_values", "missing_information", "missing_gap"),
            (json.dumps(self.payload | {"basis": "general", "status": "insufficient_evidence",
                                        "citations": [], "missing_information": ["Unknown"]}),
             "invalid_field_values", "basis", "knowledge_basis_required"),
        ]
        for text, category, field, code in cases:
            with self.subTest(category=category, field=field):
                with self.assertRaises(AnswerValidationError) as caught:
                    validate_final_answer(text, self.attempt)
                error = caught.exception
                self.assertEqual(error.category, category)
                self.assertEqual(error.issues[0].model_dump(), {"field": field, "code": code})
                self.assertNotIn("private-secret", str(error.issues))
