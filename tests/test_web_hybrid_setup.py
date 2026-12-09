"""Validate offline model staging and the hybrid setup HTTP workflow."""

import asyncio
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

import httpx

from agent_harness.rag.model_download import Artifact, PreparationError, prepare_artifacts
from agent_harness.rag.conversation import KnowledgeAttempt
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.tool_registry import ToolRegistry
from agent_harness.web.app import create_app
from agent_harness.web.controller import UIController
from agent_harness.web.document_library import DocumentLibrary
from agent_harness.web.hybrid_setup import HybridSetup
from test_web_document_import import models


class DownloadTests(unittest.TestCase):
    def test_verify_cache_confirmation_disk_space_and_partial_cleanup(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            initial = b"fixture"
            source = root / "origin"
            source.write_bytes(initial)
            target = root / "cache" / "weight"
            artifact = Artifact(target, source.as_uri(), len(initial), sha256(initial).hexdigest())
            staged = lambda accepted: prepare_artifacts([artifact], target.parent, Event(),
                                                        lambda **fields: None, confirmed_bytes=accepted)
            with self.assertRaisesRegex(PreparationError, "revised download size"):
                staged(0)
            with patch("agent_harness.rag.model_download.disk_usage", return_value=SimpleNamespace(free=0)):
                with self.assertRaisesRegex(PreparationError, "disk space"):
                    staged(len(initial))
            source.write_bytes(b"corrupt")
            with self.assertRaisesRegex(PreparationError, "integrity"):
                staged(len(initial))
            self.assertEqual(list(target.parent.iterdir()), [])
            source.write_bytes(initial)
            staged(len(initial))
            source.unlink()
            staged(0)
            self.assertEqual(target.read_bytes(), initial)


class HybridSetupTests(unittest.IsolatedAsyncioTestCase):
    async def test_blocked_launch_and_ready_models_before_first_import(self):
        root = Path(self.enterContext(TemporaryDirectory()))

        @contextmanager
        def runtime():
            yield LocalKnowledge

        setup = HybridSetup(root, artifacts=[], blockers=["Install the runtime."],
                            runtime=runtime, index_identity="hybrid-fixture")
        library = DocumentLibrary(root / "document.json", "workspace-document")
        controller = UIController(workspace=root, data_dir=root, model_factory=models, registry=ToolRegistry(),
                                  documents=library, hybrid=setup)
        app = create_app(controller, token="test")
        endpoint = "/api/knowledge/hybrid/setup"
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer test"},
        ) as client:
            self.assertEqual((await client.post(endpoint, json={"confirmed_bytes": 0})).status_code, 409)
            self.assertIsNone(controller.hybrid_job)
            setup.blockers.clear()
            self.assertEqual((await client.post(endpoint, json={"confirmed_bytes": 0})).status_code, 202)
            if controller._publishing is not None:
                await controller._publishing
            self.assertEqual(controller.hybrid_job["status"], "ready")
            self.assertIsNone(controller.knowledge)
            self.assertEqual((await client.post("/api/knowledge/import?filename=guide.md",
                                                content=b"Asset code: ZX-14")).status_code, 202)
            if controller._publishing is not None:
                await controller._publishing
            self.assertEqual(controller.knowledge.index_identity, "hybrid-fixture")

    async def test_cancel_retry_publish_and_restore_same_document(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        local_file = root / "origin"
        local_file.write_bytes(b"model")
        cached = root / "models" / "model"
        artifacts = [Artifact(cached, local_file.as_uri(), 5, sha256(b"model").hexdigest())]
        entered, release, closed, broken = Event(), Event(), Event(), Event()

        def builder(corpus):
            if broken.is_set():
                raise OSError("private path")
            return LocalKnowledge(corpus)

        @contextmanager
        def runtime():
            entered.set()
            try:
                if not release.wait(6):
                    raise RuntimeError("Test did not release runtime.")
                yield builder
            finally:
                closed.set()

        setup = HybridSetup(root / "models", blockers=[], artifacts=artifacts,
                            runtime=runtime, index_identity="hybrid-fixture")
        library = DocumentLibrary(root / "document.json", "workspace-document")
        controller = UIController(workspace=root, data_dir=root, model_factory=models, registry=ToolRegistry(),
                                  documents=library, hybrid=setup)
        app = create_app(controller, token="test")
        transport = httpx.ASGITransport(app=app)
        headers = {"Authorization": "Bearer test"}
        endpoint = "/api/knowledge/hybrid/setup"
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1", headers=headers,
        ) as client:
            async def settle():
                task = controller._publishing
                if task is not None:
                    await task

            async def state():
                return (await client.get("/api/state")).json()

            self.assertEqual((await client.post(endpoint, json={"confirmed_bytes": 5},
                                                headers={"Authorization": "invalid"})).status_code, 401)
            self.assertEqual((await client.post(endpoint, json={"confirmed_bytes": 0})).status_code, 409)
            self.assertEqual((await client.post("/api/knowledge/import?filename=guide.md",
                                                 content=b"Asset code: ZX-14")).status_code, 202)
            await settle()
            source = controller.knowledge
            previous = source.acquire_snapshot()
            turn = KnowledgeAttempt(source, "required", None)
            turn.lookup("search", "Asset code", [], None)
            self.assertTrue(turn.valid())
            response = await client.post(endpoint, json={"confirmed_bytes": 5})
            self.assertEqual(response.status_code, 202, response.text)
            identity = response.json()["id"]
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 4))
                self.assertIs(controller.knowledge, source)
                self.assertEqual((await state())["documents"]["backend"], "keyword")
                self.assertEqual((await client.post(endpoint, json={"confirmed_bytes": 0})).status_code, 409)
                self.assertEqual((await client.post("/api/knowledge/import?filename=new.md", content=b"other")).status_code, 409)
                self.assertEqual((await client.post(endpoint + "/unknown/cancel")).status_code, 404)
                self.assertEqual((await client.post(endpoint + f"/{identity}/cancel")).json()["status"], "cancelling")
            finally:
                release.set()
            await settle()
            self.assertTrue(closed.is_set())
            self.assertEqual((await state())["hybrid_setup"]["job"]["status"], "cancelled")
            self.assertEqual((await state())["hybrid_setup"]["missing_bytes"], 0)
            self.assertIs(source.acquire_snapshot(), previous)

            broken.set()
            response = await client.post(endpoint, json={"confirmed_bytes": 0})
            self.assertEqual(response.status_code, 202, response.text)
            await settle()
            failed = (await state())["hybrid_setup"]["job"]
            self.assertEqual(failed["code"], "index_failed")
            self.assertNotIn("private path", str(failed))
            self.assertTrue(turn.valid())
            broken.clear()

            response = await client.post(endpoint, json={"confirmed_bytes": 0})
            self.assertEqual(response.status_code, 202)
            await settle()
            self.assertEqual((await state())["hybrid_setup"]["job"]["status"], "ready")
            self.assertEqual((await state())["documents"]["backend"], "hybrid")
            self.assertIs(controller.knowledge, source)
            self.assertNotEqual(source.read_current_revision(), previous.revision)
            self.assertFalse(turn.valid())
            self.assertEqual(source.index_identity, "hybrid-fixture")
            self.assertEqual(source.acquire_snapshot().knowledge.corpus.evidence[0].text, "Asset code: ZX-14")

        restored = DocumentLibrary(library.path, library.identity, build=LocalKnowledge,
                                   backend="hybrid", index_identity="hybrid-fixture")
        restored.restore()
        self.assertEqual(restored.source.read_current_revision(), source.read_current_revision())
