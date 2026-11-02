"""Optional, local-only dense reference implementation; never a UI default."""

from pathlib import Path
from threading import Event
from typing import Protocol

import numpy as np

from agent_harness.rag.context import EvidenceContext, pack_evidence
from agent_harness.rag.schema import Corpus, Hit
from agent_harness.validation import require_nonblank_string, require_positive_integer


class Encoder(Protocol):
    def encode(self, texts: list[str], *, batch_size: int) -> np.ndarray: ...


def checked_vectors(values, *, rows: int, dimension: int) -> np.ndarray:
    vectors = np.asarray(values, dtype=np.float32)
    if vectors.shape != (rows, dimension) or not np.isfinite(vectors).all():
        raise ValueError("Embedding shape or finite-value validation failed.")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or np.any(norms <= 0):
        raise ValueError("Embedding vectors must have nonzero norms.")
    return vectors / norms


def validate_lengths(tokenizer, texts: list[str], *, maximum: int) -> list[int]:
    encoded = tokenizer(texts, truncation=False, padding=False, add_special_tokens=True)
    lengths = [len(ids) for ids in encoded["input_ids"]]
    for index, length in enumerate(lengths):
        if length > maximum:
            raise ValueError(f"Input {index} has {length} tokens, exceeding {maximum}; truncation is forbidden.")
    return lengths


class BGEEncoder:
    """Load an explicitly prepared local artifact, on CPU FP32, without remote code."""

    dimension = 1024

    def __init__(self, model_path: Path, *, threads: int = 4):
        import torch
        from sentence_transformers import SentenceTransformer

        if not model_path.is_dir() or not (model_path / "pytorch_model.bin").is_file():
            raise ValueError("Prepare the pinned BGE-M3 artifact before local inference.")
        require_positive_integer(threads, name="threads")
        torch.set_num_threads(threads)
        torch.set_num_interop_threads(1)
        self.model = SentenceTransformer(
            str(model_path.resolve()), device="cpu", backend="torch", local_files_only=True,
            trust_remote_code=False, token=False,
            model_kwargs={"torch_dtype": torch.float32, "use_safetensors": False, "weights_only": True,
                          "low_cpu_mem_usage": True},
        )
        self.model.eval()
        parameters = list(self.model.parameters())
        if any(p.device.type != "cpu" or (p.is_floating_point() and p.dtype != torch.float32)
               for p in parameters):
            raise ValueError("BGE reference experiment requires actual CPU FP32 parameters.")
        self.runtime = {"device": "cpu", "dtype": "float32",
                        "threads": torch.get_num_threads(), "interop_threads": torch.get_num_interop_threads(),
                        "parameters": sum(p.numel() for p in parameters),
                        "parameter_bytes": sum(p.numel() * p.element_size() for p in parameters)}
        if self.model.get_sentence_embedding_dimension() != self.dimension:
            raise ValueError("Unexpected BGE-M3 embedding dimension.")
        self.maximum = min(int(self.model.max_seq_length), 8192)
        self.lengths: list[int] = []

    def encode(self, texts: list[str], *, batch_size: int) -> np.ndarray:
        self.lengths = validate_lengths(self.model.tokenizer, texts, maximum=self.maximum)
        return self.model.encode(texts, batch_size=batch_size, show_progress_bar=False,
                                 convert_to_numpy=True, normalize_embeddings=True, precision="float32")


class DenseKnowledge:
    def __init__(self, corpus: Corpus, encoder: Encoder, *, dimension: int | None = None):
        if not corpus.evidence:
            raise ValueError("Knowledge corpus is empty.")
        self.corpus, self.encoder = corpus, encoder
        texts = [f"{u.title}\n{u.location}\n{u.text}" for u in corpus.evidence]
        vectors = np.asarray(encoder.encode(texts, batch_size=4))
        self.dimension = dimension if dimension is not None else (vectors.shape[1] if vectors.ndim == 2 else 0)
        self.vectors = checked_vectors(vectors, rows=len(texts), dimension=self.dimension)
        self.vectors.flags.writeable = False

    def search(self, query: str, *, top_k: int = 8) -> tuple[Hit, ...]:
        require_nonblank_string(query, name="query")
        require_positive_integer(top_k, name="top_k")
        vector = checked_vectors(self.encoder.encode([query], batch_size=1), rows=1, dimension=self.dimension)
        scores = self.vectors @ vector[0]
        ordered = sorted(range(len(scores)), key=lambda i: (-float(scores[i]), i))
        # Every finite cosine score participates. Score sign is not answerability.
        return tuple(Hit(self.corpus.evidence[i], float(scores[i])) for i in ordered[:top_k])

    def prepare(self, query: str, *, top_k: int = 8, max_reference_tokens: int = 4000,
                cancel_event: Event | None = None) -> EvidenceContext:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Dense retrieval cancelled.")
        result = pack_evidence(self.search(query, top_k=top_k), max_reference_tokens=max_reference_tokens)
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Dense retrieval cancelled.")
        return result
