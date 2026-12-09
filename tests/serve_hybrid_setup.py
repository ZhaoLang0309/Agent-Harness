"""Serve the browser setup flow with local artifacts and a deterministic index."""

from contextlib import contextmanager
from hashlib import sha256
import sys
from pathlib import Path
from unittest.mock import patch

from agent_harness.rag.model_download import Artifact
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.web.__main__ import _document_library, main
from agent_harness.web.hybrid_setup import HybridSetup
from serve_document_import import DocumentDemo


@contextmanager
def runtime():
    yield LocalKnowledge


def library_with_fixture(workspace, data_dir, resources, *, demo):
    library, _ = _document_library(workspace, data_dir, resources, demo=demo)
    content = b"test-model"
    origin = workspace / "test-model"
    origin.write_bytes(content)
    model_root = data_dir / "models"
    artifacts = [Artifact(model_root / "test-model", origin.as_uri(), len(content), sha256(content).hexdigest())]
    return library, HybridSetup(model_root, blockers=[], artifacts=artifacts,
                                runtime=runtime, index_identity="hybrid-browser-fixture")


if __name__ == "__main__":
    with (patch("agent_harness.web.__main__._document_library", library_with_fixture),
          patch("agent_harness.web.demo.DemoModel", DocumentDemo)):
        raise SystemExit(main(["--demo", *sys.argv[1:]]))
