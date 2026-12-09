"""Published, immutable retrieval snapshots for a single local knowledge base."""

from collections.abc import Callable
from dataclasses import dataclass

from agent_harness.rag.context import Knowledge


@dataclass(frozen=True)
class KnowledgeSnapshot:
    revision: str
    knowledge: Knowledge
    index_identity: str = "bm25-v1"


class VersionedKnowledge:
    """Build off the event loop, then publish the complete snapshot on it."""

    def __init__(self, knowledge_base_id: str, initial: Knowledge,
                 *, build: Callable[[], Knowledge] | None = None, index_identity: str = "bm25-v1"):
        self.knowledge_base_id = knowledge_base_id
        self._build = build
        self._current = self._snapshot(initial, index_identity)

    @staticmethod
    def _snapshot(knowledge: Knowledge, index_identity: str) -> KnowledgeSnapshot:
        return KnowledgeSnapshot(knowledge.corpus.fingerprint, knowledge, index_identity)

    @property
    def index_identity(self) -> str:
        return self._current.index_identity

    @property
    def can_publish(self) -> bool:
        return self._build is not None

    def acquire_snapshot(self) -> KnowledgeSnapshot:
        return self._current

    def read_current_revision(self) -> str:
        return self._current.revision

    def prepare_revision(self) -> KnowledgeSnapshot:
        if self._build is None:
            raise ValueError("No local publication source is configured.")
        return self._snapshot(self._build(), self.index_identity)

    def publish_revision(self, snapshot: KnowledgeSnapshot) -> None:
        if snapshot.revision != self._current.revision:
            self._current = snapshot

    def replace(self, knowledge: Knowledge, *, index_identity: str | None = None) -> None:
        self.publish_revision(self._snapshot(knowledge, index_identity or self.index_identity))
