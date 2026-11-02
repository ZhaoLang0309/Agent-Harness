"""Four frozen, isolated local retrieval configurations; no external inference."""

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import resource
import sys
import time

from agent_harness.rag.hybrid import HybridKnowledge
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.sources import load_corpus
from compare_bge_m3 import (check_labels, exact_corpus, file_hash, percentile95,
                            read_cases, read_freeze, resource_gates, run_worker, verify_artifact)
from diagnose_gdut import validate_cases
from diagnose_hybrid import measure_group, prepare_once, summarize_stages


FROZEN_SHA256 = "34b178cbdbe0bb2974914b9a50a3cfc4f5bea0eaf083e6c1d080373ce12e4727"


def read_protocol(path):
    if file_hash(path) != FROZEN_SHA256:
        raise ValueError("R2c recipe differs from the reviewed frozen version.")
    return read_freeze(path)


def load_inputs(args):
    protocol = read_protocol(args.freeze)
    corpora = {"gdut": load_corpus(args.manifest),
               "exact": exact_corpus(args.freeze.parent / protocol["exact_corpus_file"])}
    if corpora["gdut"].fingerprint != protocol["gdut_fingerprint"]:
        raise ValueError("GDUT corpus differs from the frozen version.")
    groups, all_cases = {}, []
    for name, spec in protocol["groups"].items():
        cases = read_cases([args.freeze.parent / file for file in spec["files"]])
        if len(cases) != spec["queries"] or sum(bool(c.required) for c in cases) != spec["answerable_queries"]:
            raise ValueError(f"Frozen group counts differ: {name}")
        check_labels(corpora[spec["corpus"]], cases)
        groups[name] = spec | {"cases": cases}
        all_cases.extend(cases)
    validate_cases(all_cases)
    if len({c.question for c in all_cases}) != len(all_cases):
        raise ValueError("Duplicate questions across frozen splits.")
    if len(all_cases) * protocol["timing_rounds"] != protocol["timed_requests_per_configuration"]:
        raise ValueError("Frozen timing sample count differs.")
    return protocol, corpora, groups


def build_knowledge(corpora, configuration, encoder, protocol):
    knowledge, index_seconds, lengths = {}, {}, {}
    for name, corpus in corpora.items():
        started = time.perf_counter()
        lexical = LocalKnowledge(corpus) if "bm25" in configuration["routes"] else None
        dense = None
        if encoder is not None:
            from agent_harness.rag.dense import DenseKnowledge
            dense = DenseKnowledge(corpus, encoder, dimension=1024)
            lengths[name] = {"max_document_tokens": max(encoder.lengths)}
        if len(configuration["routes"]) == 2:
            knowledge[name] = HybridKnowledge(corpus, bm25=lexical, dense=dense,
                candidate_window=configuration["routes"]["bm25"], rank_constant=protocol["rrf"]["rank_constant"])
        else:
            knowledge[name] = lexical if lexical is not None else dense
        index_seconds[name] = time.perf_counter() - started
    return knowledge, index_seconds, lengths


def worker(args, protocol, corpora, groups):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TOKENIZERS_PARALLELISM="false")
    configuration = next(c for c in protocol["configurations"] if c["name"] == args.worker)
    started = time.perf_counter()
    artifact = verify_artifact(args.model_dir, protocol) if "bge-m3" in configuration["routes"] else None
    integrity_seconds = time.perf_counter() - started
    encoder = None
    started = time.perf_counter()
    if artifact is not None:
        from agent_harness.rag.dense import BGEEncoder
        encoder = BGEEncoder(args.model_dir, threads=protocol["threads"])
        if any(encoder.runtime[key] != protocol[key] for key in ["threads", "interop_threads"]):
            raise ValueError("Actual thread counts differ from the recipe.")
    initialization_seconds = time.perf_counter() - started
    knowledge, index_seconds, lengths = build_knowledge(corpora, configuration, encoder, protocol)
    by_id = {case.id: case for group in groups.values() for case in group["cases"]}
    for name, identifiers in protocol["warmup_case_ids"].items():
        for identifier in identifiers:
            prepare_once(knowledge[name], by_id[identifier].question, configuration,
                         top_k=protocol["top_k"], reference_budget=protocol["reference_budget"])
    results, samples = {}, []
    for name, group in groups.items():
        corpus = corpora[group["corpus"]]
        rows, timings = measure_group(knowledge[group["corpus"]], corpus, group["cases"], configuration, protocol)
        samples.extend(timings)
        results[name] = {"role": group["role"], "corpus": corpus.fingerprint, "units": len(corpus.evidence),
            "summary": summarize_stages(rows, configuration["routes"]),
            "by_kind": {kind: summarize_stages([r for r in rows if r["kind"] == kind], configuration["routes"])
                        for kind in sorted({r["kind"] for r in rows})},
            "intent_families": {family: [r["id"] for r in rows if r["intent_family"] == family]
                                for family in sorted({r["intent_family"] for r in rows if r["intent_family"]})},
            "unlabeled_intent_cases": [r["id"] for r in rows if r["intent_family"] is None],
            "confusable_before_required": sum(r["confusable_before_required"] for r in rows),
            "prepare_p95_seconds": percentile95(timings), "cases": rows}
    if len(samples) != protocol["timed_requests_per_configuration"]:
        raise ValueError("Measured sample count differs from recipe.")
    if encoder is not None:
        from agent_harness.rag.dense import validate_lengths
        for name in corpora:
            queries = [c.question for g in groups.values() if g["corpus"] == name for c in g["cases"]]
            lengths[name] |= {"max_query_tokens": max(validate_lengths(encoder.model.tokenizer, queries,
                                maximum=encoder.maximum)), "maximum_allowed": encoder.maximum}
    from agent_harness.rag import context, dense, hybrid, retrieval, sources
    import compare_bge_m3
    import diagnose_gdut
    import diagnose_hybrid
    code = {Path(m.__file__).name: file_hash(Path(m.__file__))
            for m in [context, dense, hybrid, retrieval, sources, compare_bge_m3, diagnose_gdut, diagnose_hybrid]}
    code[Path(__file__).name] = file_hash(Path(__file__))
    packages = ["bm25s", "jieba", "numpy", "psutil"]
    if encoder is not None:
        packages += ["sentence-transformers", "transformers", "torch"]
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    p95 = percentile95(samples)
    result = {"backend": args.worker, "status": "completed", "offline": True,
        "freeze_sha256": file_hash(args.freeze), "protocol": protocol, "configuration": configuration,
        "code_sha256": code, "packages": {name: version(name) for name in packages},
        "platform": platform.platform(), "artifact": artifact,
        "encoder_runtime": encoder.runtime if encoder is not None else None,
        "integrity_seconds": integrity_seconds, "initialization_seconds": initialization_seconds,
        "index_seconds": index_seconds, "token_lengths": lengths, "peak_rss_bytes": peak,
        "timing": {"samples": len(samples), "batch_size": 1, "warmup_per_corpus": protocol["warmup_queries"],
                   "warmup_case_ids": protocol["warmup_case_ids"], "includes": protocol["timing_includes"],
                   "excludes": "JSON trace export, label diagnosis, model load and indexing",
                   "p50_seconds": sorted(samples)[len(samples) // 2], "p95_seconds": p95,
                   "samples_seconds": samples},
        "gates": resource_gates(peak, p95, protocol), "groups": results}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--freeze", type=Path, default=Path("tests/fixtures/r2c_freeze.json"))
    parser.add_argument("--model-dir", type=Path, default=Path(".local-knowledge/models/bge-m3"))
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/r2c-run"))
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--worker", choices=["bm25", "bge-m3", "rrf-8", "rrf-16"], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    protocol, corpora, groups = load_inputs(args)
    if args.validate_only:
        print(json.dumps({"freeze_sha256": file_hash(args.freeze), "groups": {
            name: {"role": g["role"], "queries": len(g["cases"])} for name, g in groups.items()},
            "timed_requests_per_configuration": protocol["timed_requests_per_configuration"]}, indent=2))
        return 0
    if args.worker:
        worker(args, protocol, corpora, groups)
        return 0
    if args.output.exists():
        parser.error("Output directory exists; retain previous attempts and choose a new path.")
    args.output.mkdir(parents=True)
    results = {}
    for configuration in protocol["configurations"]:
        name = configuration["name"]
        print(f"Running {name} in an isolated offline worker…", flush=True)
        results[name] = run_worker(args, name, protocol, script=Path(__file__))
        print(f"{name}: {results[name]['status']}", flush=True)
    summary = {"freeze_sha256": file_hash(args.freeze), "results": results,
               "production_default": "BM25 unchanged", "answer_generation": "not evaluated"}
    (args.output / "comparison.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Comparison: {args.output / 'comparison.json'}", flush=True)
    return int(any(r["status"] != "completed" or not r["gates"]["passed"] for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
