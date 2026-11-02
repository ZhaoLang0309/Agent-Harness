"""Re-score pinned R2c observations, without retrieval, models or network access."""

import argparse
import asyncio
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

from retrieval_judgments import unique_ids, validate_judgments
from retrieval_metrics import RagasIDScorer, STAGES, aggregate, score_stage

ROOT = Path(__file__).resolve().parents[1]


def block_network():
    """Process-wide guard, installed only by this dedicated offline CLI/test."""
    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["LANGSMITH_TRACING"] = "false"

    def audit(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
            raise RuntimeError("Network access is forbidden during saved-report evaluation.")
    sys.addaudithook(audit)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verified_json(path, expected):
    if digest(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def child(directory, name):
    if not isinstance(name, str) or Path(name).name != name or name in {".", ".."}:
        raise ValueError("Contract filenames must be simple basenames.")
    path = directory / name
    if path.resolve().parent != directory.resolve():
        raise ValueError("Contract file escapes its directory.")
    return path


def validate_report(report, judgments, recipe_hash):
    if (report.get("status") != "completed" or report.get("offline") is not True
            or report.get("freeze_sha256") != recipe_hash):
        raise ValueError("Report is incomplete, online or uses another frozen recipe.")
    result = {}
    for split, group in report["groups"].items():
        for observed in group["cases"]:
            identifier = observed["id"]
            case = judgments["cases"].get(identifier)
            if case is None or identifier in result or case["split"] != split:
                raise ValueError("Unknown, duplicate or misplaced case.")
            catalog = judgments["corpora"][case["corpus"]]
            if group["corpus"] != catalog["fingerprint"]:
                raise ValueError("Corpus fingerprint differs from the relevance catalog.")
            for key in ("question", "kind", "intent_family"):
                if observed.get(key) != case[key]:
                    raise ValueError(f"Case label changed: {identifier}/{key}")
            required = unique_ids([item["id"] for item in observed["required"]], name="required")
            if required != case["required_evidence_ids"]:
                raise ValueError("Mandatory evidence labels changed.")
            catalog_ids = {unit["id"]: unit for unit in catalog["units"]}
            trace = observed["trace"]
            ids = unique_ids([hit["id"] for hit in trace], name="trace")
            for rank, hit in enumerate(trace, 1):
                unit = catalog_ids.get(hit["id"])
                if (unit is None or hit["rank"] != rank
                        or any(hit[key] != unit[key] for key in ("source_id", "location"))):
                    raise ValueError("Trace has invalid evidence identity, provenance or rank.")
            selected = ids[:8]
            admitted = unique_ids(observed["admitted_ids"], name="admitted")
            omitted = unique_ids(observed["omitted_ids"], name="omitted")
            if (set(admitted) & set(omitted) or set(admitted) | set(omitted) != set(selected)
                    or admitted != [value for value in selected if value in admitted]):
                raise ValueError("Packing must partition the selected top eight and preserve order.")
            result[identifier] = dict(zip(STAGES, (ids, selected, admitted)))
    if set(result) != set(judgments["cases"]):
        raise ValueError("Report does not contain the exact frozen case set.")
    return result


def load_inputs(contract_path, run_dir):
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if (contract.get("version") != 1 or contract.get("policy") != "id-graded-v1"
            or contract.get("ragas_version") != "0.4.3" or contract.get("cutoff") != 8
            or contract.get("stages") != list(STAGES)):
        raise ValueError("Unsupported evaluation contract.")
    fixtures = contract_path.parent
    raw_judgments = verified_json(child(fixtures, contract["judgments_file"]), contract["judgments_sha256"])
    if raw_judgments["r2c_recipe_sha256"] != contract["recipe_sha256"]:
        raise ValueError("Judgments refer to a different recipe.")
    judgments = validate_judgments(raw_judgments)
    recipe = verified_json(child(fixtures, contract["recipe_file"]), contract["recipe_sha256"])
    for name, expected in recipe["case_files"].items():
        verified_json(child(fixtures, name), expected)
    if set(contract["report_sha256"]) != {"bm25.json", "bge-m3.json", "rrf-8.json", "rrf-16.json"}:
        raise ValueError("Exactly four frozen R2c reports are required.")
    reports = {}
    for name, expected in contract["report_sha256"].items():
        report = verified_json(child(run_dir, name), expected)
        observations = validate_report(report, judgments, contract["recipe_sha256"])
        reports[name.removesuffix(".json")] = (report, observations)
    return contract, judgments, reports


def summarize(cases):
    result = {}
    for stage in STAGES:
        rows = [case["stages"][stage] for case in cases]
        result[stage] = {"metrics": aggregate(rows),
                         "returned_count_distribution": dict(sorted(Counter(
                             row["returned_count"] for row in rows).items())),
                         "empty_answerable_cases": sum(row["eligible_case"] and not row["returned_count"]
                                                       for row in rows)}
    return result


async def rescore(contract_path, run_dir):
    contract, judgments, reports = load_inputs(contract_path, run_dir)
    scorer = RagasIDScorer()
    result = {"policy": contract["policy"], "contract_sha256": digest(contract_path),
              "judgments_sha256": contract["judgments_sha256"], "recipe_sha256": contract["recipe_sha256"],
              "input_report_sha256": contract["report_sha256"], "review": judgments["review"],
              "code_sha256": {name: digest(Path(__file__).with_name(name)) for name in
                              ("rescore_retrieval.py", "retrieval_metrics.py", "retrieval_judgments.py")},
              "execution": {"ragas_version": "0.4.3", "metrics": ["IDBasedContextPrecision", "IDBasedContextRecall"],
                            "network": "blocked by process audit hook", "retrieval_rerun": False,
                            "model_or_llm_judge": False, "aggregation": contract["aggregation"]},
              "configurations": {}}
    for name, (original, observations) in reports.items():
        cases = []
        for identifier, stages in observations.items():
            case = judgments["cases"][identifier]
            cases.append({key: case[key] for key in ("id", "split", "kind", "intent_family")} | {
                "stages": {stage: await score_stage(ids, case, stage, scorer)
                           for stage, ids in stages.items()}})
        result["configurations"][name] = {
            "cases": cases, "overall": summarize(cases),
            "by_split": {split: summarize([c for c in cases if c["split"] == split])
                         for split in sorted({c["split"] for c in cases})},
            "by_kind": {kind: summarize([c for c in cases if c["kind"] == kind])
                        for kind in sorted({c["kind"] for c in cases})},
            "historical_resources_not_retimed": {
                "timing": original["timing"], "effective_peak_rss_bytes": original["effective_peak_rss_bytes"]}}
    return result


def write_new(path, result):
    """Link a complete temporary file into place without overwriting existing data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "tests/fixtures/rag_eval_contract_v1.json")
    parser.add_argument("--run-dir", type=Path, default=ROOT / ".local-knowledge/r2c-run")
    parser.add_argument("--output", type=Path, default=ROOT / ".local-knowledge/r2c-ragas-v1.json")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    block_network()
    if args.validate_only:
        _, judgments, reports = load_inputs(args.contract, args.run_dir)
        print(f"Validated {len(reports)} reports / {len(judgments['cases'])} cases each; no inference.")
        return
    if args.output.exists():
        raise FileExistsError(f"Refusing to overwrite: {args.output}")
    result = asyncio.run(rescore(args.contract, args.run_dir))
    write_new(args.output, result)
    print(f"Saved offline scores: {args.output}")


if __name__ == "__main__":
    main()
