"""Local BGE-M3 dense vectors and Qwen3 relevance logits on Apple Silicon."""

import gc
import os
from pathlib import Path
from threading import Lock

import numpy as np

from agent_harness.rag.artifacts import file_hash
from agent_harness.rag.dense import checked_vectors


def _cancel(signal):
    if signal is not None and signal.is_set():
        raise InterruptedError("Local RAG inference cancelled.")


class MLXEncoder:
    dimension = 1024

    def __init__(self, path: Path):
        os.environ["HF_HUB_OFFLINE"] = "1"
        from mlx_embeddings.utils import load
        self.model, self.tokenizer = load(str(path.resolve()),
            tokenizer_config={"local_files_only": True, "trust_remote_code": False})
        self.model.eval()
        self.identity = "bge-m3-mlx-fp16-cls-normalized-v1:" + file_hash(path / "model.safetensors")
        self.lock = Lock()

    def encode(self, texts: list[str], *, batch_size: int = 4) -> np.ndarray:
        import mlx.core as mx
        output = []
        with self.lock:
            for start in range(0, len(texts), batch_size):
                batch = self.tokenizer(texts[start:start + batch_size], padding=True, truncation=False,
                                       return_tensors="np")
                if batch["input_ids"].shape[1] > 8192:
                    raise ValueError("BGE-M3 input exceeds 8192 tokens; truncation is forbidden.")
                hidden = self.model(mx.array(batch["input_ids"]),
                                    attention_mask=mx.array(batch["attention_mask"])).last_hidden_state
                # The conversion's sample uses mean pooling; BGE-M3 dense uses CLS.
                vectors = hidden[:, 0, :].astype(mx.float32)
                vectors = vectors / mx.maximum(mx.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
                mx.eval(vectors)
                output.extend(np.asarray(vectors).tolist())
        return checked_vectors(output, rows=len(texts), dimension=self.dimension)

    def close(self):
        self.model = self.tokenizer = None
        gc.collect()
        import mlx.core as mx
        mx.clear_cache()


class MLXReranker:
    def __init__(self, path: Path):
        os.environ["HF_HUB_OFFLINE"] = "1"
        from mlx_lm import load
        self.model, self.tokenizer = load(str(path.resolve()),
            tokenizer_config={"local_files_only": True, "trust_remote_code": False})
        self.model.eval()
        self.yes = self.tokenizer.convert_tokens_to_ids("yes")
        self.no = self.tokenizer.convert_tokens_to_ids("no")
        if self.yes is None or self.no is None or self.yes == self.no:
            raise ValueError("Reranker tokenizer must provide distinct yes/no tokens.")
        self.lock = Lock()

    def _score_tokens(self, tokens):
        import mlx.core as mx
        # Qwen3's standard final projection, restricted to the position we score.
        hidden = self.model.model(mx.array([tokens]))[:, -1:, :]
        logits = (self.model.model.embed_tokens.as_linear(hidden) if self.model.args.tie_word_embeddings
                  else self.model.lm_head(hidden))
        margin = logits[0, -1, self.yes].astype(mx.float32) - logits[0, -1, self.no].astype(mx.float32)
        mx.eval(margin)
        return float(margin.item())

    def score(self, query, units, *, cancel_event=None):
        scores = []
        with self.lock:
            for unit in units:
                _cancel(cancel_event)
                document = f"{unit.title}\n{unit.location}\n{unit.text}"
                prompt = ('<|im_start|>system\nJudge whether the Document meets the requirements based on the Query '
                          'and the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
                          '<|im_start|>user\n<Instruct>: Given a web search query, retrieve relevant passages that answer the query\n'
                          f'<Query>: {query}\n<Document>: {document}<|im_end|>\n'
                          '<|im_start|>assistant\n<think>\n\n</think>\n\n')
                tokens = self.tokenizer.encode(prompt, add_special_tokens=False)
                if len(tokens) > 2048:
                    raise ValueError("Reranker pair exceeds the baseline 2048-token limit; truncation is forbidden.")
                # Score one pair at a time to bound activation memory and observe cancellation.
                scores.append(self._score_tokens(tokens))
                _cancel(cancel_event)
        return scores

    def close(self):
        self.model = self.tokenizer = None
        gc.collect()
        import mlx.core as mx
        mx.clear_cache()
