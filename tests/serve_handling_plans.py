"""Run the local GDUT browser demo with repeatable HP-06 / HP-07 faults."""

import sys
from unittest.mock import patch

from agent_harness.rag.context import pack_evidence
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.web.__main__ import main


prepare = LocalKnowledge.prepare


def prepare_with_plan_faults(self, query, **options):
    if "验收：检索故障" in query:
        raise OSError("HP-07 simulated retrieval fault")
    result = prepare(self, query, **options)
    if "误删" in query and "恢复计划" in query:
        remaining = tuple(hit for hit in result.candidates
                          if (hit.evidence.source_id, hit.evidence.location) != ("S3", "四、误删令牌配置"))
        return pack_evidence(remaining, max_reference_tokens=options.get("max_reference_tokens", 4000))
    return result


if __name__ == "__main__":
    with patch.object(LocalKnowledge, "prepare", prepare_with_plan_faults):
        raise SystemExit(main(["--demo", *sys.argv[1:]]))
