"""Prepare a candidate local hybrid index without modifying the active library."""

from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from agent_harness.rag.context import Knowledge
from agent_harness.rag.imported import imported_corpus
from agent_harness.rag.model_download import Artifact, PreparationError, check_cancelled, prepare_artifacts, size_matches
from agent_harness.rag.schema import Corpus
from agent_harness.web.document_library import DocumentRevision


type Build = Callable[[Corpus], Knowledge]
type Runtime = Callable[[], AbstractContextManager[Build]]


@dataclass(frozen=True)
class PreparedHybrid:
    resources: ExitStack
    build: Build
    revision: DocumentRevision | None


class HybridSetup:
    def __init__(self, root: Path, *, blockers: list[str], artifacts: list[Artifact],
                 runtime: Runtime | None, index_identity: str):
        self.root = root
        self.blockers = blockers
        self.artifacts = artifacts
        self.runtime = runtime
        self.index_identity = index_identity
        self.revised_bytes: int | None = None

    def missing_bytes(self) -> int:
        estimate = sum(artifact.size for artifact in self.artifacts if not size_matches(artifact))
        return max(estimate, self.revised_bytes or 0)

    def prepare(self, active: DocumentRevision | None, cancel: Event, report: Callable[..., None],
                confirmed_bytes: int) -> PreparedHybrid:
        if self.runtime is None:
            raise PreparationError("unsupported", "The local hybrid runtime is unavailable.")
        prepare_artifacts(self.artifacts, self.root, cancel, report, confirmed_bytes=confirmed_bytes)
        check_cancelled(cancel)
        report(stage="starting")
        with ExitStack() as resources:
            build = resources.enter_context(self.runtime())
            check_cancelled(cancel)
            report(stage="indexing")
            try:
                if active is None:
                    probe = imported_corpus("probe.txt", b"Harness readiness probe.", self.index_identity)
                    if not build(probe).prepare("readiness", cancel_event=cancel).admitted:
                        raise ValueError("The probe did not return its known passage.")
                    revision = None
                else:
                    corpus = imported_corpus(active.filename, active.text.encode("utf-8"), self.index_identity)
                    candidate = build(corpus)
                    candidate.prepare("harness readiness", cancel_event=cancel)
                    revision = DocumentRevision(active.filename, active.text, candidate)
            except InterruptedError:
                raise
            except Exception as error:
                raise PreparationError("index_failed", "Could not build or query the hybrid index. Current search remains available.") from error
            check_cancelled(cancel)
            return PreparedHybrid(resources.pop_all(), build, revision)
