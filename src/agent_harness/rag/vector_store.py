"""An embedded persistent Chroma collection using explicitly supplied vectors."""

from hashlib import sha256
import json
from pathlib import Path

from agent_harness.rag.dense import checked_vectors
from agent_harness.rag.schema import Hit
from agent_harness.validation import require_nonblank_string, require_positive_integer


class ChromaKnowledge:
    def __init__(self, corpus, encoder, directory: Path, *, client=None):
        self.corpus, self.encoder = corpus, encoder
        if not corpus.evidence:
            raise ValueError("Knowledge corpus is empty.")
        ids = [unit.id for unit in corpus.evidence]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate evidence IDs.")
        texts = [f"{unit.title}\n{unit.location}\n{unit.text}" for unit in corpus.evidence]
        signature = sha256(json.dumps([corpus.fingerprint, encoder.identity, ids, texts],
                                     ensure_ascii=False).encode()).hexdigest()
        if client is None:
            import chromadb
            from chromadb.config import Settings
            client = chromadb.PersistentClient(path=str(directory.resolve()),
                                              settings=Settings(anonymized_telemetry=False))
        self.client = client
        self.collection = client.get_or_create_collection(
            "rag-" + signature[:32], metadata={"hnsw:space": "cosine", "signature": signature},
            embedding_function=None)
        saved = self.collection.get(include=["documents"])
        if dict(zip(saved["ids"], saved["documents"], strict=True)) != dict(zip(ids, texts, strict=True)):
            # A failed initial import can leave an incomplete collection; rebuild it.
            vectors = checked_vectors(encoder.encode(texts, batch_size=4), rows=len(ids), dimension=encoder.dimension)
            if saved["ids"]:
                self.collection.delete(ids=saved["ids"])
            self.collection.upsert(ids=ids, documents=texts, embeddings=vectors.tolist(), metadatas=[
                {"source_id": u.source_id, "location": u.location, "version": u.version,
                 **({"url": u.url} if u.url is not None else {})}
                for u in corpus.evidence])
            verified = self.collection.get(include=["documents"])
            if dict(zip(verified["ids"], verified["documents"], strict=True)) != dict(zip(ids, texts, strict=True)):
                raise ValueError("The local vector index is incomplete.")
        self.units = {unit.id: unit for unit in corpus.evidence}
        self.positions = {identifier: n for n, identifier in enumerate(ids)}

    def search(self, query: str, *, top_k: int = 8):
        require_nonblank_string(query, name="query")
        require_positive_integer(top_k, name="top_k")
        vectors = checked_vectors(self.encoder.encode([query], batch_size=1), rows=1,
                                  dimension=self.encoder.dimension)
        data = self.collection.query(query_embeddings=vectors.tolist(),
                                     n_results=min(top_k, len(self.units)), include=["distances"])
        hits = [Hit(self.units[identifier], 1 - float(distance))
                for identifier, distance in zip(data["ids"][0], data["distances"][0], strict=True)]
        return tuple(sorted(hits, key=lambda hit: (-hit.score, self.positions[hit.evidence.id])))
