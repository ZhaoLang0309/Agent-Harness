"""Frozen CPU-FP32 BGE-M3 versus BM25 experiment; inference workers are offline."""

import argparse
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import resource
import signal
import subprocess
import sys
import time

from pydantic import TypeAdapter

from agent_harness.rag.schema import Corpus, Evidence
from agent_harness.rag.sources import load_corpus
from diagnose_gdut import QueryCase, diagnose_case, summarize, validate_cases


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def read_freeze(path: Path) -> dict:
    protocol = json.loads(path.read_text())
    for name, digest in protocol["case_files"].items():
        if Path(name).name != name or file_hash(path.parent / name) != digest:
            raise ValueError(f"Frozen test hash mismatch: {name}")
    return protocol


def read_cases(paths: list[Path]) -> list[QueryCase]:
    return validate_cases([case for path in paths for case in TypeAdapter(list[QueryCase]).validate_json(path.read_bytes())])


def exact_corpus(path: Path) -> Corpus:
    data = json.loads(path.read_text())
    fingerprint = file_hash(path)
    units = tuple(Evidence(id="E" + hashlib.sha256(f"{fingerprint}:{doc['source_id']}".encode()).hexdigest()[:16],
                           source_id=doc["source_id"], title=doc["title"], location=doc["location"], text=doc["text"],
                           url=f"https://example.invalid/{doc['source_id']}", version=fingerprint)
                  for doc in data["documents"])
    if len({u.source_id for u in units}) != len(units):
        raise ValueError("Duplicate fictional source IDs.")
    return Corpus(fingerprint, units)


def check_labels(corpus: Corpus, cases: list[QueryCase]) -> None:
    sources = {u.source_id for u in corpus.evidence}
    for case in cases:
        for source, location in case.required:
            if sum(u.source_id == source and location in u.location for u in corpus.evidence) != 1:
                raise ValueError(f"Invalid evidence label in {case.id}.")
        if not set(case.confusable_sources) <= sources:
            raise ValueError(f"Invalid confusable label in {case.id}.")


def groups(manifest: Path, freeze: Path, protocol: dict):
    root = freeze.parent
    gdut = load_corpus(manifest)
    if gdut.fingerprint != protocol["gdut_fingerprint"]:
        raise ValueError("GDUT corpus differs from frozen baseline.")
    items = {
        "gdut": (gdut, read_cases([root / name for name in ["gdut_cases.json", "gdut_r2_cases.json", "r2b_language_cases.json"]])),
        "exact": (exact_corpus(root / "r2b_exact_corpus.json"), read_cases([root / "r2b_exact_cases.json"])),
    }
    for corpus, cases in items.values():
        check_labels(corpus, cases)
    return items


def percentile95(samples: list[float]) -> float:
    return sorted(samples)[math.ceil(0.95 * len(samples)) - 1]


def resource_gates(peak_rss: int, p95: float, protocol: dict) -> dict:
    memory = peak_rss <= protocol["peak_rss_limit_bytes"]
    latency = p95 <= protocol["p95_limit_seconds"]
    return {"peak_memory_passed": memory, "latency_passed": latency, "passed": memory and latency}


def verify_artifact(path: Path, protocol: dict) -> dict:
    record = json.loads((path / "artifact.json").read_text())
    if record["repo"] != protocol["model_repo"] or record["revision"] != protocol["model_revision"]:
        raise ValueError("Model revision differs from frozen protocol.")
    expected_weight = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"
    if record.get("files", {}).get("pytorch_model.bin", {}).get("sha256") != expected_weight:
        raise ValueError("Model manifest lacks the official pinned weight hash.")
    for name, info in record["files"].items():
        local = (path / name).resolve()
        if not local.is_relative_to(path.resolve()) or file_hash(local) != info["sha256"]:
            raise ValueError("Local model artifact failed integrity verification.")
    return record


def worker(args, protocol: dict, items) -> None:
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                      HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TOKENIZERS_PARALLELISM="false")
    artifact = None
    started = time.perf_counter()
    if args.worker == "bge-m3":
        artifact = verify_artifact(args.model_dir, protocol)
    integrity_seconds = time.perf_counter() - started
    started = time.perf_counter()
    encoder = None
    if args.worker == "bge-m3":
        from agent_harness.rag.dense import BGEEncoder
        encoder = BGEEncoder(args.model_dir, threads=protocol["threads"])
    else:
        from agent_harness.rag.retrieval import LocalKnowledge
    initialization_seconds = time.perf_counter() - started
    result_groups, timings, index_seconds, lengths = {}, [], {}, {}
    for name, (corpus, cases) in items.items():
        started = time.perf_counter()
        if encoder is not None:
            from agent_harness.rag.dense import DenseKnowledge, validate_lengths
            knowledge = DenseKnowledge(corpus, encoder, dimension=1024)
            lengths[name] = {"max_document_tokens": max(encoder.lengths),
                            "max_query_tokens": max(validate_lengths(encoder.model.tokenizer, [c.question for c in cases], maximum=encoder.maximum)),
                            "maximum_allowed": encoder.maximum}
        else:
            knowledge = LocalKnowledge(corpus)
        index_seconds[name] = time.perf_counter() - started
        for case in cases[:protocol["warmup_queries"]]:
            knowledge.prepare(case.question, top_k=protocol["top_k"], max_reference_tokens=protocol["reference_budget"])
        group_timings = []
        for _ in range(protocol["timing_rounds"]):
            for case in cases:
                started = time.perf_counter()
                knowledge.prepare(case.question, top_k=protocol["top_k"], max_reference_tokens=protocol["reference_budget"])
                group_timings.append(time.perf_counter() - started)
        timings.extend(group_timings)
        rows = [diagnose_case(knowledge, case, top_k=protocol["top_k"], max_reference_tokens=protocol["reference_budget"]) for case in cases]
        result_groups[name] = {
            "corpus": corpus.fingerprint, "units": len(corpus.evidence), "summary": summarize(rows),
            "by_kind": {kind: summarize([r for r in rows if r["kind"] == kind]) for kind in sorted({r["kind"] for r in rows})},
            "confusable_before_required": sum(r["confusable_before_required"] for r in rows),
            "prepare_p95_seconds": percentile95(group_timings), "cases": rows,
        }
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    p95 = percentile95(timings)
    packages = ["bm25s", "jieba", "numpy"] + (["sentence-transformers", "transformers", "torch"] if encoder else [])
    from agent_harness.rag import context, dense, retrieval, sources
    code_hashes = {Path(module.__file__).name: file_hash(Path(module.__file__))
                   for module in (context, dense, retrieval, sources)}
    code_hashes["diagnose_gdut.py"] = file_hash(Path(__file__).with_name("diagnose_gdut.py"))
    code_hashes["compare_bge_m3.py"] = file_hash(Path(__file__))
    result = {"backend": args.worker, "status": "completed", "offline": True,
              "freeze_sha256": file_hash(args.freeze), "protocol": protocol,
              "code_sha256": code_hashes,
              "packages": {p: version(p) for p in packages}, "platform": platform.platform(),
              "artifact": artifact, "integrity_seconds": integrity_seconds,
              "initialization_seconds": initialization_seconds, "index_seconds": index_seconds,
              "encoder_runtime": encoder.runtime if encoder is not None else None,
              "token_lengths": lengths, "peak_rss_bytes": peak,
              "timing": {"samples": len(timings), "batch_size": 1, "warmup_per_corpus": protocol["warmup_queries"],
                         "includes": "query embedding/tokenization, exact ranking and evidence packing; no cached query vectors",
                         "p50_seconds": sorted(timings)[len(timings)//2], "p95_seconds": p95,
                         "samples_seconds": timings},
              "gates": resource_gates(peak, p95, protocol), "groups": result_groups}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def stop_owned(process):
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


def run_worker(args, backend: str, protocol: dict, *, script: Path | None = None) -> dict:
    import psutil

    output = args.output / f"{backend}.json"
    command = [sys.executable, str((script or Path(__file__)).resolve()), str(args.manifest.resolve()),
               "--freeze", str(args.freeze.resolve()), "--model-dir", str(args.model_dir.resolve()),
               "--worker", backend, "--output", str(output.resolve())]
    environment = os.environ | {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
                                "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "TOKENIZERS_PARALLELISM": "false",
                                "OMP_NUM_THREADS": str(protocol["threads"]), "MKL_NUM_THREADS": str(protocol["threads"])}
    observed_peak, stopped_for_memory = 0, False
    with (args.output / f"{backend}.log").open("w") as log:
        process = subprocess.Popen(command, env=environment, stdout=log, stderr=log, start_new_session=True)
        try:
            monitor = psutil.Process(process.pid)
            while process.poll() is None:
                try:
                    observed_peak = max(observed_peak, monitor.memory_info().rss)
                except psutil.NoSuchProcess:
                    pass
                if observed_peak > protocol["peak_rss_limit_bytes"]:
                    stopped_for_memory = True
                    stop_owned(process)
                    break
                time.sleep(0.02)
        finally:
            stop_owned(process)
    if stopped_for_memory:
        result = {"backend": backend, "status": "memory_limit_exceeded", "observed_peak_rss_bytes": observed_peak,
                  "gates": {"passed": False}, "notice": "Worker stopped; quality/latency results incomplete, not a passing result."}
    elif process.returncode != 0 or not output.exists():
        result = {"backend": backend, "status": "worker_failed", "exit_code": process.returncode,
                  "log": f"{backend}.log", "gates": {"passed": False}}
    else:
        result = json.loads(output.read_text())
        result["observed_peak_rss_bytes"] = observed_peak
        result["effective_peak_rss_bytes"] = max(result["peak_rss_bytes"], observed_peak)
        result["gates"] = resource_gates(result["effective_peak_rss_bytes"], result["timing"]["p95_seconds"], protocol)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--freeze", type=Path, default=Path("tests/fixtures/r2b_freeze.json"))
    parser.add_argument("--model-dir", type=Path, default=Path(".local-knowledge/models/bge-m3"))
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/r2b-run"))
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--worker", choices=["bm25", "bge-m3"], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    protocol = read_freeze(args.freeze)
    items = groups(args.manifest, args.freeze, protocol)
    if args.validate_only:
        print(json.dumps({"freeze_sha256": file_hash(args.freeze), "groups": {name: {"units": len(c.evidence), "queries": len(q)} for name,(c,q) in items.items()}}, indent=2))
        return 0
    if args.worker:
        worker(args, protocol, items)
        return 0
    if args.output.exists():
        parser.error("Output already exists; choose another run directory to retain previous attempts.")
    args.output.mkdir(parents=True)
    results = {}
    for backend in ["bm25", "bge-m3"]:
        print(f"Running {backend} in a separate offline worker…", flush=True)
        results[backend] = run_worker(args, backend, protocol)
        print(f"{backend}: {results[backend]['status']}", flush=True)
    summary = {"freeze_sha256": file_hash(args.freeze), "results": results,
               "production_default": "BM25 unchanged", "answer_generation": "not evaluated"}
    (args.output / "comparison.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Comparison: {args.output / 'comparison.json'}", flush=True)
    return int(any(r["status"] == "worker_failed" for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
