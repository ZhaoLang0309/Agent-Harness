"""Run the fixed local corpus through MLX/Chroma, then optionally score offline IDs."""

import argparse
import asyncio
from hashlib import sha256
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import resource
import statistics

from retrieval_judgments import validate_judgments
from retrieval_metrics import STAGES, RagasIDScorer, aggregate, score_stage
from rescore_retrieval import block_network, write_new


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def observe(args):
    from compare_hybrid import load_inputs
    from agent_harness.rag.artifacts import model_manifest
    from agent_harness.rag.local import local_pipeline
    import mlx.core as mx
    protocol, corpora, groups = load_inputs(args)
    rows = []
    for corpus_name, corpus in corpora.items():
        with local_pipeline(corpus, args.model_dir, args.index_dir) as knowledge:
            cases = [(group_name, case) for group_name, group in groups.items()
                     if group["corpus"] == corpus_name for case in group["cases"]]
            knowledge.prepare(cases[0][1].question)
            for split, case in cases:
                result = knowledge.prepare_detailed(case.question)
                rows.append({"id": case.id, "question": case.question, "split": split, "kind": case.kind,
                    "stages": {"candidate_union": [r.hit.evidence.id for r in result.ranking],
                               "fused_top8": [r.hit.evidence.id for r in result.ranking[:8]],
                               "reranked_top8": [r.evidence.id for r in result.reranked[:8]],
                               "admitted_context": [u.id for u in result.context.admitted]},
                    "reranked": [{"id": r.evidence.id, "score": r.score} for r in result.reranked],
                    "timings": result.timings})
                print(f"Observed {case.id}", flush=True)
    elapsed = [row["timings"]["total"] for row in rows]
    from agent_harness.rag import mlx_models, pipeline, vector_store, context, answer
    report = {"version": 1, "backend": "mlx-chroma-hybrid-qwen-rerank", "offline": True,
        "models": model_manifest(), "freeze_sha256": digest(args.freeze),
        "judgments_sha256": digest(args.judgments), "platform": platform.platform(),
        "packages": {n: version(n) for n in ["mlx", "mlx-lm", "mlx-embeddings", "chromadb", "bm25s"]},
        "code_sha256": {Path(m.__file__).name: digest(Path(m.__file__))
                        for m in [mlx_models, pipeline, vector_store, context, answer]},
        "observations": rows, "resources": {
            "process_peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "mlx_peak_allocated_bytes": mx.get_peak_memory(),
            "note": "Shared unified memory: do not add MLX allocation to RSS. Model loading/indexing excluded from timings.",
            "query_count": len(elapsed), "warmup_queries_per_corpus": 1,
            "p50_seconds": statistics.median(elapsed),
            "p95_seconds": sorted(elapsed)[min(len(elapsed) - 1, math.ceil(len(elapsed) * .95) - 1)]},
        "answer_quality": "Not measured; no answer model or external model API called."}
    write_new(args.output, report)


async def score(args):
    # This mode also runs in the isolated Ragas environment, without MLX or source text.
    report = json.loads(args.input.read_text(encoding="utf-8"))
    if report["freeze_sha256"] != digest(args.freeze) or report["judgments_sha256"] != digest(args.judgments):
        raise ValueError("Observation inputs differ from the frozen labels.")
    judgments = validate_judgments(json.loads(args.judgments.read_text(encoding="utf-8")))
    observations = report["observations"]
    if len(observations) != len(judgments["cases"]) or {r["id"] for r in observations} != set(judgments["cases"]):
        raise ValueError("Observations must contain every query exactly once.")
    scorer = RagasIDScorer()
    rows = []
    for row in observations:
        if set(row["stages"]) != {"candidate_union", "fused_top8", "reranked_top8", "admitted_context"}:
            raise ValueError("Observations have an unknown or missing stage.")
        case = judgments["cases"][row["id"]]
        if any(row[key] != case[key] for key in ["question", "kind", "split"]):
            raise ValueError("Observation query labels changed.")
        stages = {name: await score_stage(ids, case,
                  name if name in STAGES else "admitted_context", scorer)
                  for name, ids in row["stages"].items()}
        rows.append({"id": row["id"], "split": row["split"], "kind": row["kind"], "stages": stages})
    def summarize(items):
        return {stage: aggregate([r["stages"][stage] for r in items]) for stage in observations[0]["stages"]}
    result = {"version": 1, "observations_sha256": digest(args.input), "review": judgments["review"],
              "ragas_version": "0.4.3", "overall": summarize(rows),
              "by_split": {s: summarize([r for r in rows if r["split"] == s]) for s in sorted({r["split"] for r in rows})},
              "by_kind": {k: summarize([r for r in rows if r["kind"] == k]) for k in sorted({r["kind"] for r in rows})},
              "cases": rows, "answer_quality": report["answer_quality"]}
    write_new(args.output, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path(".local-knowledge/gdut/manifest.json"))
    parser.add_argument("--model-dir", type=Path, default=Path(".local-knowledge/models/mlx"))
    parser.add_argument("--index-dir", type=Path, default=Path(".local-knowledge/chroma"))
    parser.add_argument("--freeze", type=Path, default=Path("tests/fixtures/r2c_freeze.json"))
    parser.add_argument("--judgments", type=Path, default=Path("tests/fixtures/rag_relevance_v1.json"))
    parser.add_argument("--input", type=Path, help="Score an existing observation file using Ragas; no model inference.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; choose a new filename.")
    block_network()
    if args.input:
        asyncio.run(score(args))
    else:
        observe(args)


if __name__ == "__main__":
    main()
