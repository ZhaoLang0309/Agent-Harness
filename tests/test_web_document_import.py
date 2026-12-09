"""Offline integration checks for the browser-managed document and its citations."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from threading import Event

import httpx

from agent_harness.rag.imported import DocumentInputError, imported_corpus, MAX_IMPORT_BYTES
from agent_harness.tool_registry import ToolRegistry
from agent_harness.web.app import create_app
from agent_harness.web.controller import UIController
from agent_harness.web.document_library import DocumentLibrary
from serve_document_import import DocumentDemo


class ImportedCorpusTests(unittest.TestCase):
    def test_exact_lines_revisions_and_invalid_uploads(self):
        data = "Heading\r\n\r\nAsset code: ZX-14\r\n  Keep this indent.".encode()
        corpus = imported_corpus("guide.md", data, "keyword")
        unit = corpus.evidence[1]
        self.assertEqual(unit.text, "Asset code: ZX-14\n  Keep this indent.")
        self.assertEqual(unit.location, "Lines 3–4")
        self.assertIsNone(unit.url)
        self.assertNotEqual(corpus.fingerprint, imported_corpus("guide.md", data, "hybrid").fingerprint)
        for name, invalid in [("../x.txt", b"text"), ("x.pdf", b"text"), ("x.md", b" "),
                              ("x.md", b"\xff"), ("x.md", b"a" * (MAX_IMPORT_BYTES + 1))]:
            with self.subTest(name=name), self.assertRaises(DocumentInputError):
                imported_corpus(name, invalid, "keyword")


@asynccontextmanager
async def models():
    yield DocumentDemo()


class DocumentImportTests(unittest.IsolatedAsyncioTestCase):
    def make_app(self, root, **options):
        library = DocumentLibrary(root / "document.json", "test-document", **options)
        controller = UIController(workspace=root, data_dir=root, model_factory=models,
                                  registry=ToolRegistry(), documents=library)
        app = create_app(controller, token="test")
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
                                   headers={"Authorization": "Bearer test"})
        return app, client, library

    async def state(self, client):
        return (await client.get("/api/state")).json()

    async def upload(self, client, data, revision="", expected=202):
        response = await client.post("/api/knowledge/import", params={"filename": "guide.md", "revision": revision},
                                     content=data)
        self.assertEqual(response.status_code, expected, response.text)

    async def settled(self, client, *, session=None):
        async with asyncio.timeout(8):
            while True:
                if session is None:
                    status = (await self.state(client))["documents"]["job"]["status"]
                    if status != "processing":
                        return status
                else:
                    value = (await client.get(f"/api/sessions/{session}")).json()
                    if value["run"]["status"] != "running":
                        self.assertEqual(value["run"]["status"], "completed", value["run"])
                        return value
                await asyncio.sleep(0.01)

    async def ask(self, client, session, prompt, *, required=False):
        response = await client.post(f"/api/sessions/{session}/runs", json={
            "prompt": prompt, "knowledge_mode": "required" if required else "auto",
        })
        self.assertEqual(response.status_code, 202, response.text)
        return await self.settled(client, session=session)

    async def test_publish_replace_and_restart_preserve_conversation_and_citations(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        app, client, library = self.make_app(root)
        async with app.router.lifespan_context(app), client:
            key = (await client.post("/api/sessions", json={})).json()["id"]
            first = await self.ask(client, key, "hello")
            self.assertEqual((await client.post("/api/knowledge/import", content=b"x",
                                               headers={"Authorization": "invalid"})).status_code, 401)
            await self.upload(client, b"x" * (MAX_IMPORT_BYTES + 1), expected=413)
            await self.upload(client, b"Asset code: ZX-14")
            self.assertEqual(await self.settled(client), "ready")
            revision = (await self.state(client))["knowledge"]["fingerprint"]
            answer = await self.ask(client, key, "Asset code", required=True)
            self.assertEqual([item["content"] for item in answer["prior_chat"]],
                             [item["content"] for item in first["messages"]])
            cited = answer["knowledge_turns"][-1]["retrieval"]["admitted"][0]
            self.assertEqual(cited["text"], "Asset code: ZX-14")
            self.assertIsNone(cited["url"])
            empty = await self.ask(client, key, "星际宇宙超新星", required=True)
            self.assertEqual(empty["knowledge_turns"][-1]["structured_answer"]["status"], "insufficient_evidence")
            await self.upload(client, b"Asset code: ZX-15", expected=409)
            with patch.object(library, "build", side_effect=ValueError("private path")):
                await self.upload(client, b"Asset code: ZX-15", revision)
                self.assertEqual(await self.settled(client), "failed")
                self.assertNotIn("private path", str(await self.state(client)))
            self.assertEqual((await self.state(client))["knowledge"]["fingerprint"], revision)
            await self.upload(client, b"Asset code: ZX-16", revision)
            self.assertEqual(await self.settled(client), "ready")

        app, client, _ = self.make_app(root)
        async with app.router.lifespan_context(app), client:
            self.assertEqual((await self.state(client))["documents"]["filename"], "guide.md")
            answer = await self.ask(client, key, "Asset code", required=True)
            self.assertEqual([item["content"] for item in answer["prior_chat"]],
                             [item["content"] for item in first["messages"]])
            self.assertEqual(answer["knowledge_turns"][0]["retrieval"]["admitted"][0], cited)
            self.assertEqual(answer["knowledge_turns"][-1]["retrieval"]["admitted"][0]["text"], "Asset code: ZX-16")

    async def test_chat_during_background_import_and_hybrid_publication(self):
        from agent_harness.rag.pipeline import RAGPipeline
        from agent_harness.rag.retrieval import LocalKnowledge
        from agent_harness.rag.vector_store import ChromaKnowledge
        from test_rag_pipeline import Ranker
        from test_vector_store import Encoder

        root = Path(self.enterContext(TemporaryDirectory()))
        unblock = Event()

        def build(corpus):
            if not unblock.wait(5):
                raise RuntimeError("Test did not release indexing.")
            lexical = LocalKnowledge(corpus)
            dense = ChromaKnowledge(corpus, Encoder(), root / "index")
            return RAGPipeline(corpus, lexical, dense, Ranker())

        app, client, _ = self.make_app(root, build=build, backend="hybrid", index_identity="hybrid-test")
        async with app.router.lifespan_context(app), client:
            await self.upload(client, b"Asset code: ZX-14")
            try:
                self.assertEqual((await self.state(client))["documents"]["job"]["status"], "processing")
                await self.upload(client, b"second upload", expected=409)
                key = (await client.post("/api/sessions", json={})).json()["id"]
                previous = await self.ask(client, key, "hello")
                self.assertTrue(previous["messages"])
            finally:
                unblock.set()
            self.assertEqual(await self.settled(client), "ready")
            self.assertEqual((await self.state(client))["documents"]["backend"], "hybrid")
            answer = await self.ask(client, key, "Asset code", required=True)
            self.assertEqual(answer["knowledge_turns"][0]["retrieval"]["index_identity"], "hybrid-test")
