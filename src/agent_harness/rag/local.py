"""Default local RAG assembly; the caller owns its model lifetime."""

from contextlib import contextmanager, ExitStack

from agent_harness.rag.artifacts import verify_models
from agent_harness.rag.pipeline import RAGPipeline
from agent_harness.rag.retrieval import LocalKnowledge


@contextmanager
def local_pipeline(corpus, model_root, index_dir):
    from agent_harness.rag.mlx_models import MLXEncoder, MLXReranker
    from agent_harness.rag.vector_store import ChromaKnowledge

    paths = verify_models(model_root)
    with ExitStack() as resources:
        encoder = MLXEncoder(paths["embedding"])
        resources.callback(encoder.close)
        reranker = MLXReranker(paths["reranker"])
        resources.callback(reranker.close)
        dense = ChromaKnowledge(corpus, encoder, index_dir)
        yield RAGPipeline(corpus, LocalKnowledge(corpus), dense, reranker)
