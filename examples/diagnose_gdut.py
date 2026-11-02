"""Focused GDUT retrieval diagnostics, not answer evaluation or a model client."""

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import statistics
import time
from typing import Annotated, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.sources import load_corpus
from agent_harness.validation import FrozenModel, NonblankString, require_positive_integer


class QueryCase(FrozenModel):
    id: NonblankString
    question: NonblankString
    kind: Literal["reference", "paraphrase", "unanswerable", "clarification", "cross_language", "mixed_language", "exact_string"] = "reference"
    intent_family: NonblankString | None = None
    confusable_sources: list[NonblankString] = Field(default_factory=list)
    required: list[Annotated[list[NonblankString], Field(min_length=2, max_length=2)]] = Field(max_length=8)
    note: str | None = None

    @model_validator(mode="after")
    def check_labels(self) -> Self:
        if self.kind in {"unanswerable", "clarification"} and self.required:
            raise ValueError("Non-answerable cases must not specify supporting evidence.")
        # The original R1 manifest uses an empty required list for B10.
        if self.kind == "reference" and not self.required:
            return self.model_copy(update={"kind": "unanswerable"})
        if self.kind in {"paraphrase", "cross_language", "mixed_language", "exact_string"} and not self.required:
            raise ValueError("Answerable paraphrases need source locations.")
        if len({tuple(pair) for pair in self.required}) != len(self.required):
            raise ValueError("Duplicate required evidence labels.")
        if {pair[0] for pair in self.required} & set(self.confusable_sources):
            raise ValueError("Required and confusable source labels must be disjoint.")
        return self


def validate_cases(cases: list[QueryCase]) -> list[QueryCase]:
    if not cases or len(cases) > 256 or len({case.id for case in cases}) != len(cases):
        raise ValueError("Supply 1-256 cases with unique IDs.")
    return cases


def diagnose_case(knowledge, case: QueryCase, *, top_k: int = 8,
                  max_reference_tokens: int = 4000) -> dict:
    require_positive_integer(top_k, name="top_k")
    expected = []
    for source, location in case.required:
        matches = [u for u in knowledge.corpus.evidence if u.source_id == source and location in u.location]
        if len(matches) != 1:
            raise ValueError(f"{case.id}: label must resolve to exactly one evidence unit: {source}/{location}")
        expected.append(matches[0])
    started = time.perf_counter()
    context = knowledge.prepare(case.question, top_k=top_k, max_reference_tokens=max_reference_tokens)
    prepare_seconds = time.perf_counter() - started
    full_hits = knowledge.search(case.question, top_k=len(knowledge.corpus.evidence))
    ranks = {hit.evidence.id: n for n, hit in enumerate(full_hits, 1)}
    admitted = {unit.id for unit in context.admitted}
    query_tokens = set(knowledge.tokens(case.question)) if hasattr(knowledge, "tokens") else None
    requirements = []
    for unit in expected:
        rank = ranks.get(unit.id)
        stage = ("admitted" if unit.id in admitted else "no_positive_match" if rank is None
                 else "below_cutoff" if rank > top_k else "budget_omitted")
        indexed = f"{unit.title}\n{unit.location}\n{unit.text}"
        requirements.append({"id": unit.id, "source_id": unit.source_id, "location": unit.location,
                             "rank": rank, "stage": stage,
                             "overlap_tokens": sorted(query_tokens & set(knowledge.tokens(indexed))) if query_tokens is not None else None})
    cutoffs = sorted({1, 3, 8, top_k})
    recall = {str(k): sum(ranks.get(u.id, float("inf")) <= k for u in expected) / len(expected)
              for k in cutoffs} if expected else None
    complete = {str(k): value == 1 for k, value in recall.items()} if recall is not None else None
    first = min((ranks[u.id] for u in expected if u.id in ranks), default=None)
    confused_ranks = [i for i, hit in enumerate(full_hits, 1) if hit.evidence.source_id in case.confusable_sources]
    return {"id": case.id, "kind": case.kind, "intent_family": case.intent_family, "question": case.question,
            "tokens": sorted(query_tokens) if query_tokens is not None else None, "required": requirements,
            "confusable_before_required": bool(confused_ranks) and (first is None or min(confused_ranks) < first),
            "recall_at_k": recall, "complete_at_k": complete,
            "reciprocal_rank_at_8": (1 / first if first is not None and first <= 8 else 0) if expected else None,
            "complete_admission": all(u.id in admitted for u in expected) if expected else None,
            "admitted_ids": [u.id for u in context.admitted], "omitted_ids": list(context.omitted),
            "top_candidates": [{"id": h.evidence.id, "source_id": h.evidence.source_id,
                                "location": h.evidence.location, "score": h.score}
                               for h in context.candidates],
            "prepare_seconds": prepare_seconds, "answer_quality": "not evaluated"}


def summarize(rows: list[dict]) -> dict:
    answerable = [row for row in rows if row["recall_at_k"] is not None]
    keys = answerable[0]["recall_at_k"] if answerable else []
    return {"cases": len(rows), "answerable_cases": len(answerable),
            "non_answerable_cases": len(rows) - len(answerable),
            "mean_recall_at_k": {k: statistics.mean(row["recall_at_k"][k] for row in answerable) for k in keys},
            "complete_coverage_at_k": {k: statistics.mean(int(row["complete_at_k"][k]) for row in answerable) for k in keys},
            "complete_admission_rate": statistics.mean(int(row["complete_admission"]) for row in answerable) if answerable else None,
            "mrr_at_8": statistics.mean(row["reciprocal_rank_at_8"] for row in answerable) if answerable else None,
            "required_unit_stages": dict(Counter(item["stage"] for row in answerable for item in row["required"])),
            "generation": "Not evaluated; non-answerable retrieval is not a refusal test."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--cases", type=Path, action="append", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--reference-budget", type=int, default=4000)
    args = parser.parse_args(argv)
    try:
        cases, case_versions = [], []
        for path in args.cases:
            data = path.read_bytes()
            if len(data) > 1048576:
                raise ValueError("Case manifest exceeds one MiB.")
            cases.extend(TypeAdapter(list[QueryCase]).validate_json(data))
            case_versions.append({"file": path.name, "sha256": hashlib.sha256(data).hexdigest()})
        cases = validate_cases(cases)
        corpus = load_corpus(args.manifest)
        knowledge = LocalKnowledge(corpus)
        rows = [diagnose_case(knowledge, case, top_k=args.top_k, max_reference_tokens=args.reference_budget) for case in cases]
    except (OSError, ValueError) as error:
        parser.error(str(error))
    from agent_harness.rag import context, retrieval, sources
    code = {Path(module.__file__).name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for module in (context, retrieval, sources)}
    report = {"corpus": corpus.fingerprint, "case_manifests": case_versions, "code_sha256": code,
              "diagnostic_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "packages": {name: version(name) for name in ["bm25s", "jieba", "beautifulsoup4"]},
              "settings": {"top_k": args.top_k, "reference_budget": args.reference_budget,
                           "bm25": "lucene", "k1": 1.5, "b": 0.75, "tokenizer": "jieba search / NFKC lowercase / HMM=False"},
              "notice": "Author-created development cases, already inspected; not a held-out benchmark or answer-quality result.",
              "summary": summarize(rows), "by_kind": {kind: summarize([row for row in rows if row["kind"] == kind])
                                                       for kind in sorted({row["kind"] for row in rows})}, "cases": rows}
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"Report: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
