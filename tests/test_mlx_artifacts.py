"""Model loading accepts only the pinned local file set, never remote identifiers."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_harness.rag.artifacts import model_manifest, verify_models


class ArtifactTests(unittest.TestCase):
    def test_selected_repositories_have_fixed_revisions_and_weight_hashes(self):
        specs = model_manifest()
        self.assertEqual(set(specs), {"embedding", "reranker"})
        for spec in specs.values():
            self.assertEqual(len(spec["revision"]), 40)
            self.assertIn("model.safetensors", spec["files"])
            self.assertEqual(len(spec["files"]["model.safetensors"]["sha256"]), 64)

    def test_missing_truncated_and_modified_files_are_rejected(self):
        expected = {"embedding": {"directory": "model", "files": {
            "config.json": {"bytes": 2, "sha256": sha256(b"{}").hexdigest()}}}}
        with TemporaryDirectory() as directory, patch("agent_harness.rag.artifacts.model_manifest", return_value=expected):
            root = Path(directory)
            (root / "model").mkdir()
            for content in (None, b"{", b"[]"):
                if content is not None:
                    (root / "model/config.json").write_bytes(content)
                with self.subTest(content=content), self.assertRaises(ValueError):
                    verify_models(root)
            (root / "model/config.json").write_bytes(b"{}")
            self.assertEqual(verify_models(root)["embedding"], (root / "model").resolve())
