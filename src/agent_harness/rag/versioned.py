"""Published, immutable retrieval snapshots for a single local knowledge base."""

from collections.abc import Callable
from dataclasses import dataclass

from agent_harness.rag.context import Knowledge


@dataclass(frozen=True)
class KnowledgeSnapshot:
    revision: str
    knowledge: Knowledge


class VersionedKnowledge:
    """Build off the event loop, then publish the complete snapshot on it."""

    def __init__(self, knowledge_base_id: str, initial: Knowledge,
                 *, build: Callable[[], Knowledge] | None = None, index_identity: str = "bm25-v1"):
        self.knowledge_base_id = knowledge_base_id
        self.index_identity = index_identity
        self._build = build
        self._current = self._snapshot(initial)

    @staticmethod
    def _snapshot(knowledge: Knowledge) -> KnowledgeSnapshot:
        return KnowledgeSnapshot(knowledge.corpus.fingerprint, knowledge)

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
        return self._snapshot(self._build())

    def publish_revision(self, snapshot: KnowledgeSnapshot) -> None:
        if snapshot.revision != self._current.revision:
            self._current = snapshot
