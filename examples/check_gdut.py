"""Report real evidence coverage; never generates answers or calls a model."""

import argparse
import json
from pathlib import Path

from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.sources import load_corpus


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    corpus = load_corpus(args.manifest)
    knowledge = LocalKnowledge(corpus)
    results = []
    for case in json.loads(args.cases.read_text()):
        context = knowledge.prepare(case["question"])
        missing = [pair for pair in case["required"] if not any(
            unit.source_id == pair[0] and pair[1] in unit.location for unit in context.admitted)]
        results.append({"id": case["id"], "required": case["required"], "missing": missing,
                        "admitted": [{"source": u.source_id, "location": u.location} for u in context.admitted],
                        "answer_quality": "not evaluated"})
        print(f"{case['id']}: {'MISSING ' + str(missing) if missing else 'evidence covered' if case['required'] else 'insufficiency case; generation not evaluated'}")
    report = {"corpus": corpus.fingerprint, "units": len(corpus.evidence),
              "settings": {"top_k": 8, "max_reference_tokens": 4000, "method": "lucene", "k1": 1.5, "b": 0.75,
                           "tokenizer": "jieba search / NFKC lowercase / HMM=False"}, "cases": results}
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return int(any(item["missing"] for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
