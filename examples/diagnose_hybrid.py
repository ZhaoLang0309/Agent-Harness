"""Single-pass retrieval observations and stage metrics; no answer generation."""

from dataclasses import asdict
import statistics
import time

from agent_harness.rag.context import pack_evidence
from diagnose_gdut import summarize


def prepare_once(knowledge, query, configuration, *, top_k, reference_budget):
    routes = configuration["routes"]
    if len(routes) > 1:
        if any(window != knowledge.candidate_window for window in routes.values()):
            raise ValueError("Declared route windows differ from the hybrid retriever.")
        started = time.perf_counter()
        result = knowledge.prepare_detailed(query, top_k=top_k, max_reference_tokens=reference_budget)
        elapsed = time.perf_counter() - started
        trace = [{"id": row.hit.evidence.id, "source_id": row.hit.evidence.source_id,
                  "location": row.hit.evidence.location, "rank": rank, "score": row.hit.score,
                  "routes": {c.route: {k: v for k, v in asdict(c).items() if k != "route"}
                             for c in row.contributions}}
                 for rank, row in enumerate(result.ranking, 1)]
        return result.context, trace, elapsed
    route, window = next(iter(routes.items()))
    started = time.perf_counter()
    hits = knowledge.search(query, top_k=window)
    context = pack_evidence(hits[:top_k], max_reference_tokens=reference_budget)
    elapsed = time.perf_counter() - started
    trace = [{"id": hit.evidence.id, "source_id": hit.evidence.source_id,
              "location": hit.evidence.location, "rank": rank, "score": hit.score,
              "routes": {route: {"rank": rank, "raw_score": hit.score, "rrf_score": None}}}
             for rank, hit in enumerate(hits, 1)]
    return context, trace, elapsed


def diagnose_preparation(corpus, case, context, trace, routes, *, top_k):
    expected = []
    for source, location in case.required:
        matches = [u for u in corpus.evidence if u.source_id == source and location in u.location]
        if len(matches) != 1:
            raise ValueError(f"Invalid evidence label: {case.id}/{source}/{location}")
        expected.append(matches[0])
    by_id = {row["id"]: row for row in trace}
    admitted = {u.id for u in context.admitted}
    selected = {hit.evidence.id for hit in context.candidates}
    requirements = []
    for unit in expected:
        found = by_id.get(unit.id)
        stage = ("admitted" if unit.id in admitted else "not_in_candidate_union" if found is None
                 else "below_fused_cutoff" if unit.id not in selected else "budget_omitted")
        requirements.append({"id": unit.id, "source_id": unit.source_id, "location": unit.location,
                             "rank": found["rank"] if found else None, "stage": stage,
                             "route_ranks": {name: found["routes"].get(name, {}).get("rank") if found else None
                                             for name in routes}})
    ranks = {identifier: row["rank"] for identifier, row in by_id.items()}
    cutoffs = sorted({1, 3, 8, top_k})
    recall = {str(k): sum(ranks.get(u.id, float("inf")) <= k for u in expected) / len(expected)
              for k in cutoffs} if expected else None
    route_recall = {name: sum(name in by_id.get(u.id, {}).get("routes", {}) for u in expected) / len(expected)
                    for name in routes} if expected else None
    union_recall = sum(u.id in by_id for u in expected) / len(expected) if expected else None
    first = min((ranks[u.id] for u in expected if u.id in ranks), default=None)
    confused = [row["rank"] for row in trace if row["source_id"] in case.confusable_sources]
    return {"id": case.id, "question": case.question, "kind": case.kind, "intent_family": case.intent_family,
            "required": requirements, "route_recall": route_recall,
            "union_recall": union_recall, "union_complete": union_recall == 1 if expected else None,
            "recall_at_k": recall, "complete_at_k": {k: value == 1 for k, value in recall.items()} if recall else None,
            "reciprocal_rank_at_8": (1 / first if first is not None and first <= 8 else 0) if expected else None,
            "complete_admission": all(u.id in admitted for u in expected) if expected else None,
            "confusable_before_required": bool(confused) and (first is None or min(confused) < first),
            "candidate_overlap": sum(len(row["routes"]) > 1 for row in trace),
            "union_size": len(trace), "route_sizes": {name: sum(name in row["routes"] for row in trace) for name in routes},
            "admitted_ids": [u.id for u in context.admitted], "omitted_ids": list(context.omitted),
            "trace": trace, "answer_quality": "not evaluated"}


def summarize_stages(rows, routes):
    answerable = [row for row in rows if row["union_recall"] is not None]
    return summarize(rows) | {
        "mean_union_recall": statistics.mean(r["union_recall"] for r in answerable) if answerable else None,
        "union_complete_rate": statistics.mean(r["union_complete"] for r in answerable) if answerable else None,
        "route_complete_rates": {name: statistics.mean(r["route_recall"][name] == 1 for r in answerable)
                                 if answerable else None for name in routes},
    }


def measure_group(knowledge, corpus, cases, configuration, protocol):
    rows, samples, signatures = [], [], {}
    for round_index in range(protocol["timing_rounds"]):
        for case in cases:
            try:
                context, trace, elapsed = prepare_once(knowledge, case.question, configuration,
                    top_k=protocol["top_k"], reference_budget=protocol["reference_budget"])
            except Exception as error:
                raise RuntimeError(f"{configuration['name']} case {case.id} failed in round {round_index + 1}") from error
            samples.append(elapsed)
            signature = ([(r["id"], sorted((name, c["rank"]) for name, c in r["routes"].items())) for r in trace],
                         [u.id for u in context.admitted], context.omitted)
            if round_index == 0:
                signatures[case.id] = signature
                rows.append(diagnose_preparation(corpus, case, context, trace, configuration["routes"],
                                                 top_k=protocol["top_k"]))
            elif signature != signatures[case.id]:
                raise RuntimeError(f"{case.id} rankings/admission changed between rounds.")
    return rows, samples
