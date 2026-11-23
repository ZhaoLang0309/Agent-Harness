"""Default local RAG assembly; the caller owns its model lifetime."""

from contextlib import contextmanager, ExitStack

from agent_harness.rag.artifacts import verify_models
from agent_harness.rag.pipeline import RAGPipeline
from agent_harness.rag.retrieval import LocalKnowledge


@contextmanager
def local_pipeline_builder(model_root, index_dir, *, reranker=None):
    from agent_harness.rag.mlx_models import MLXEncoder, MLXReranker
    from agent_harness.rag.vector_store import ChromaKnowledge

    paths = verify_models(model_root, names=None if reranker is None else ("embedding",))
    with ExitStack() as resources:
        encoder = MLXEncoder(paths["embedding"])
        resources.callback(encoder.close)
        if reranker is None:
            reranker = MLXReranker(paths["reranker"])
            resources.callback(reranker.close)

        def build(corpus):
            dense = ChromaKnowledge(corpus, encoder, index_dir)
            return RAGPipeline(corpus, LocalKnowledge(corpus), dense, reranker)

        yield build


@contextmanager
def local_pipeline(corpus, model_root, index_dir):
    with local_pipeline_builder(model_root, index_dir) as build:
        yield build(corpus)
