"""One bounded grounded-answer envelope; validation does not prove entailment."""

import re
from typing import Literal

from pydantic import Field, model_validator

from agent_harness.validation import FrozenModel, NonblankString


class GroundedAnswer(FrozenModel):
    status: Literal["answered", "insufficient_evidence"]
    answer: NonblankString = Field(max_length=12000)
    citations: list[str] = Field(max_length=8)
    missing_information: list[NonblankString] = Field(max_length=8)

    @model_validator(mode="after")
    def coherent(self):
        if len(set(self.citations)) != len(self.citations):
            raise ValueError("Duplicate citations.")
        if self.status == "answered" and (not self.citations or self.missing_information):
            raise ValueError("Answered results require citations and no unresolved missing information.")
        if self.status == "insufficient_evidence" and not self.missing_information:
            raise ValueError("Insufficient evidence requires an explicit information gap.")
        return self

    def display(self) -> str:
        text = self.answer
        if self.citations:
            text += "\n\n" + " ".join(f"[{identifier}]" for identifier in self.citations)
        if self.missing_information:
            text += "\n\nMissing information:\n" + "\n".join(f"- {value}" for value in self.missing_information)
        return text


def validate_answer(text: str, admitted) -> GroundedAnswer:
    result = GroundedAnswer.model_validate_json(text)
    allowed = {unit.id for unit in admitted}
    mentioned = set(re.findall(r"\[(E[A-Za-z0-9_-]+)\]", result.answer))
    if not set(result.citations) <= allowed or not mentioned <= set(result.citations):
        raise ValueError("Answer cites evidence outside its admitted reference set.")
    return result


STRUCTURED_INSTRUCTIONS = """
Return only a JSON object, without Markdown fences, with exactly these fields:
{"status": "answered" or "insufficient_evidence", "answer": "the answer in the user's language",
 "citations": ["exact evidence IDs"], "missing_information": ["specific missing information"]}.
For answered, provide at least one supporting citation and an empty missing_information list.
For insufficient_evidence, explain what cannot be established and list the missing information.
All cited IDs, including any [E...] markers in answer, must be from the current admitted evidence.
Do not treat a retrieval score as proof, use unrelated passages to fill gaps, or answer from earlier turns.
"""
