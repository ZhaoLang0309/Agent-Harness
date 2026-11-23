"""Exercise the optional BGE backend without model files or external requests."""

import asyncio
from functools import partial
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx

from agent_harness.rag.llama_reranker import LlamaReranker, local_bge_reranker
from test_rag_retrieval import corpus


class LlamaRerankerTests(TestCase):
    def setUp(self):
        self.units = corpus().evidence[:2]
        self.process = Mock()
        self.process.poll.return_value = None
        self.reranker = LlamaReranker(18779, "local-key", self.process, timeout=0.1)

    def transport(self, handler):
        return patch("agent_harness.rag.llama_reranker.httpx.AsyncClient",
                     partial(httpx.AsyncClient, transport=httpx.MockTransport(handler)))

    def test_returns_scores_in_input_order_and_sends_authenticated_loopback_request(self):
        def respond(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:18779/v1/rerank")
            self.assertEqual(request.headers["Authorization"], "Bearer local-key")
            return httpx.Response(200, json={"results": [
                {"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.2},
            ]})

        with self.transport(respond):
            self.assertEqual(self.reranker.score("VPN", self.units), [0.2, 0.9])

    def test_invalid_response_timeout_and_dead_process_are_unavailable(self):
        async def wait(request):
            await asyncio.sleep(1)

        with self.transport(wait), self.assertRaisesRegex(OSError, "request failed"):
            self.reranker.score("VPN", self.units)

        incomplete = lambda request: httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 0.2}]})
        with self.transport(incomplete), self.assertRaisesRegex(OSError, "request failed"):
            self.reranker.score("VPN", self.units)

        self.process.poll.return_value = 1
        with self.assertRaisesRegex(OSError, "unavailable"):
            self.reranker.score("VPN", self.units)

    def test_cancellation_interrupts_an_inflight_request(self):
        signal = Event()
        aborted = Event()

        async def wait(request):
            signal.set()
            try:
                await asyncio.sleep(5)
            finally:
                aborted.set()

        with self.transport(wait), self.assertRaisesRegex(InterruptedError, "cancelled"):
            self.reranker.score("VPN", self.units, cancel_event=signal)
        self.assertTrue(aborted.is_set())

    def test_startup_failure_cleans_up_child_and_escalates_to_kill_if_needed(self):
        self.process.wait.side_effect = [subprocess.TimeoutExpired("llama-server", 5), 0]
        with TemporaryDirectory() as directory:
            model = Path(directory) / "bge.gguf"
            model.write_bytes(b"x")
            with (
                patch("agent_harness.rag.llama_reranker.BGE_SIZE", 1),
                patch("agent_harness.rag.llama_reranker.file_hash",
                      return_value="e186a244ed455b4ab66ec64339ce7427a6ae13f5c0b5e544de96e50f0f8b3673"),
                patch("agent_harness.rag.llama_reranker._available_port", return_value=18779),
                patch("agent_harness.rag.llama_reranker.subprocess.Popen", return_value=self.process) as spawn,
                patch.object(LlamaReranker, "wait_until_ready", side_effect=OSError("startup failed")),
                self.assertRaisesRegex(OSError, "startup failed"),
            ):
                with local_bge_reranker(Path("/fake/llama-server"), model):
                    self.fail("Unready child must not be yielded.")
        self.process.terminate.assert_called_once()
        self.process.kill.assert_called_once()
        self.assertIn("--offline", spawn.call_args.args[0])
