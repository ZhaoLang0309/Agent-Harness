"""Build one local document off-loop and keep the last complete publication."""

from collections.abc import Callable
from dataclasses import dataclass
import json
from pathlib import Path

from agent_harness.rag.context import Knowledge
from agent_harness.rag.imported import MAX_IMPORT_BYTES, imported_corpus
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.schema import Corpus
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.session import write_text_atomic


@dataclass(frozen=True)
class DocumentRevision:
    filename: str
    text: str
    knowledge: Knowledge


class DocumentLibrary:
    def __init__(self, path: Path, identity: str, *,
                 build: Callable[[Corpus], Knowledge] = LocalKnowledge,
                 index_identity: str = "bm25-upload-v1", backend: str = "keyword"):
        self.path = path
        self.identity = identity
        self.build = build
        self.index_identity = index_identity
        self.backend = backend
        self.source: VersionedKnowledge | None = None
        self.filename: str | None = None
        self.active: DocumentRevision | None = None
        self.job: dict | None = None

    def prepare(self, filename: str, data: bytes) -> DocumentRevision:
        corpus = imported_corpus(filename, data, self.index_identity)
        return DocumentRevision(filename, data.decode("utf-8"), self.build(corpus))

    def restore(self) -> None:
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(MAX_IMPORT_BYTES * 6 + 4097)
            document = json.loads(raw)
        except FileNotFoundError:
            return
        except Exception:
            self.job = {"id": None, "status": "failed", "error": "Saved document could not be loaded. Import it again."}
            return
        try:
            if document.get("backend") == "keyword":
                self.backend, self.index_identity, self.build = "keyword", "bm25-upload-v1", LocalKnowledge
            if document.get("filename") is None:
                return
            filename, data = document["filename"], document["text"].encode("utf-8")
            try:
                revision = self.prepare(filename, data)
            except Exception:
                if self.backend != "hybrid":
                    raise
                self.backend, self.index_identity, self.build = "keyword", "bm25-upload-v1", LocalKnowledge
                revision = self.prepare(filename, data)
        except Exception:
            self.job = {"id": None, "status": "failed", "error": "Saved document could not be loaded. Import it again."}
            return
        self._activate(revision)

    def publish(self, revision: DocumentRevision) -> None:
        self._persist(self.backend, revision)
        self._activate(revision)

    def _persist(self, backend: str, revision: DocumentRevision | None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_text_atomic(path=self.path, content=json.dumps(
            {"backend": backend, "filename": revision.filename if revision else None,
             "text": revision.text if revision else None}, ensure_ascii=False))

    def remember_backend(self) -> None:
        self._persist(self.backend, self.active)

    def _activate(self, revision: DocumentRevision) -> None:
        if self.source is None:
            self.source = VersionedKnowledge(self.identity, revision.knowledge, index_identity=self.index_identity)
        else:
            self.source.replace(revision.knowledge, index_identity=self.index_identity)
        self.active = revision
        self.filename = revision.filename

    def enable_hybrid(self, build: Callable[[Corpus], Knowledge], index_identity: str,
                      revision: DocumentRevision | None) -> None:
        self._persist("hybrid", revision)
        self.build, self.index_identity, self.backend = build, index_identity, "hybrid"
        if revision is not None:
            self._activate(revision)
