"""Explicit ID/graded retrieval metrics; optional Ragas imports are isolated."""

from collections import Counter
from importlib.metadata import version
import math
import os
import statistics

from retrieval_judgments import unique_ids


METRICS = ("id_context_precision", "relevant_id_recall", "required_id_recall",
           "required_complete", "ndcg_at_8", "required_mrr_at_8")
STAGES = ("candidate_union", "fused_top8", "admitted_context")


class RagasIDScorer:
    """Only the two pinned ID metrics, never evaluate() defaults or LLM factories."""

    def __init__(self):
        os.environ["RAGAS_DO_NOT_TRACK"] = "true"
        if version("ragas") != "0.4.3":
            raise ValueError("This contract requires ragas==0.4.3.")
        from ragas import SingleTurnSample
        from ragas.metrics import IDBasedContextPrecision, IDBasedContextRecall
        self.sample = SingleTurnSample
        self.precision_metric = IDBasedContextPrecision()
        self.recall_metric = IDBasedContextRecall()

    async def _score(self, metric, predicted, reference, *, expected_na):
        value = float(await metric.single_turn_ascore(self.sample(
            retrieved_context_ids=predicted, reference_context_ids=reference)))
        if not math.isfinite(value):
            if expected_na and math.isnan(value):
                return None
            raise ValueError("Ragas returned a nonfinite score for defined input.")
        if not 0 <= value <= 1:
            raise ValueError("Ragas returned a score outside [0, 1].")
        return value

    async def precision(self, predicted, reference):
        return await self._score(self.precision_metric, predicted, reference, expected_na=not predicted)

    async def recall(self, predicted, reference):
        return await self._score(self.recall_metric, predicted, reference, expected_na=not reference)


async def score_stage(predicted, case, stage, scorer, *, cutoff=8):
    if stage not in STAGES or cutoff != 8:
        raise ValueError("Unknown stage or unsupported cutoff.")
    unique_ids(predicted, name="retrieved IDs")
    grades = case["all_grades"]
    if not set(predicted) <= set(grades):
        raise ValueError("Retrieved evidence ID is outside the canonical catalog.")
    metrics = dict.fromkeys(METRICS)
    reasons = {}
    unjudged_returned = [value for value in predicted if grades[value] is None]
    result = {"retrieved_ids": predicted, "returned_count": len(predicted),
              "unjudged_returned": unjudged_returned, "eligible_case": case["status"] == "answerable",
              "metrics": metrics, "reasons": reasons}
    if case["status"] != "answerable":
        result["reasons"] = dict.fromkeys(METRICS, "non_answerable_reference")
        return result
    required = case["required_evidence_ids"]
    relevant = [value for value, grade in grades.items() if grade in {1, 2}]
    if not predicted:
        reasons["id_context_precision"] = "empty_predictions"
    elif unjudged_returned:
        reasons["id_context_precision"] = "unjudged_retrieved"
    else:
        metrics["id_context_precision"] = await scorer.precision(predicted, relevant)
    incomplete = None in grades.values()
    if incomplete:
        reasons["relevant_id_recall"] = "incomplete_relevance_judgments"
    else:
        metrics["relevant_id_recall"] = await scorer.recall(predicted, relevant)
    metrics["required_id_recall"] = await scorer.recall(predicted, required)
    metrics["required_complete"] = float(set(required) <= set(predicted))
    if stage == "candidate_union":
        reasons["ndcg_at_8"] = reasons["required_mrr_at_8"] = "unordered_candidate_union"
    else:
        metrics["required_mrr_at_8"] = next((1 / rank for rank, value in enumerate(predicted[:cutoff], 1)
                                             if value in required), 0.0)
        if incomplete:
            reasons["ndcg_at_8"] = "incomplete_relevance_judgments"
        else:
            def dcg(values):
                return math.fsum((2 ** grade - 1) / math.log2(rank + 1)
                                 for rank, grade in enumerate(values, 1))
            ideal = dcg(sorted(grades.values(), reverse=True)[:cutoff])
            metrics["ndcg_at_8"] = dcg([grades[value] for value in predicted[:cutoff]]) / ideal
    for name, value in metrics.items():
        if value is None and name not in reasons:
            raise ValueError(f"Undefined metric without an explicit reason: {name}")
    return result


def aggregate(rows):
    result = {}
    for name in METRICS:
        values = [row["metrics"][name] for row in rows if row["metrics"][name] is not None]
        result[name] = {"mean": statistics.mean(values) if values else None, "total_cases": len(rows),
                        "eligible_cases": sum(row["eligible_case"] for row in rows),
                        "numeric_cases": len(values),
                        "na_reasons": dict(Counter(row["reasons"][name] for row in rows
                                                   if row["metrics"][name] is None))}
    return result
