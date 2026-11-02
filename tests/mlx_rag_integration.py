"""Explicit local-model smoke check; excluded from ordinary offline unit discovery."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from rescore_retrieval import block_network
from agent_harness.rag.artifacts import verify_models
from agent_harness.rag.mlx_models import MLXEncoder, MLXReranker
from agent_harness.rag.schema import Evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path(".local-knowledge/models/mlx"))
    args = parser.parse_args()
    block_network()
    paths = verify_models(args.model_dir)
    with ExitStack() as resources:
        encoder = MLXEncoder(paths["embedding"])
        resources.callback(encoder.close)
        texts = ["手机安装aTrust，选择CAS用户登录。", "学校的服务器托管服务需要单位提出申请并提交材料。"]
        batch = encoder.encode(texts, batch_size=2)
        single = encoder.encode(texts[:1], batch_size=1)
        assert batch.shape == (2, 1024) and np.isfinite(batch).all()
        np.testing.assert_allclose(np.linalg.norm(batch, axis=1), 1, atol=1e-5)
        assert float(batch[0] @ single[0]) > .999, "Padding changed the embedding."
        reranker = MLXReranker(paths["reranker"])
        resources.callback(reranker.close)
        import mlx.core as mx
        tokens = reranker.tokenizer.encode("A short reference test.", add_special_tokens=False)
        full = reranker.model(mx.array([tokens]))[0, -1, :].astype(mx.float32)
        expected = float((full[reranker.yes] - full[reranker.no]).item())
        np.testing.assert_allclose(reranker._score_tokens(tokens), expected, atol=1e-3, rtol=1e-3)
        units = [Evidence(id=f"E{n:016x}", source_id="smoke", title="Service guide", url="https://example.org",
                          version="test", location="paragraph", text=text) for n, text in enumerate(texts)]
        scores = reranker.score("手机如何登录VPN？", units)
        assert len(scores) == 2 and all(np.isfinite(scores)) and scores[0] > scores[1], scores
        print("Local MLX checks passed: finite normalized vectors, batch padding, relevance scoring; network blocked.")


if __name__ == "__main__":
    main()
