"""Prepare the pinned local embedding and reranking models."""

import argparse
from pathlib import Path
from threading import Event

from agent_harness.rag.model_download import PreparationError, model_artifacts, prepare_artifacts


def prepare(root: Path, *, mlx_reranker: bool = False) -> None:
    artifacts = model_artifacts(root, mlx_reranker=mlx_reranker)
    previous_stage = None

    def report(**state):
        nonlocal previous_stage
        stage = state.get("stage")
        if stage is not None and stage != previous_stage:
            previous_stage = stage
            print(stage.capitalize(), flush=True)

    prepare_artifacts(artifacts, root, Event(), report, confirmed_bytes=sum(item.size for item in artifacts))
    print(f"Verified local RAG models: {root.resolve()}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/models/mlx"))
    parser.add_argument("--mlx-reranker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        prepare(args.output, mlx_reranker=args.mlx_reranker)
    except (PreparationError, OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
