"""Own a local llama-server for the verified BGE GGUF reranker."""

import asyncio
from contextlib import contextmanager
import math
import os
from pathlib import Path
import secrets
import socket
import subprocess
from threading import Event
from time import monotonic, sleep

import httpx

from agent_harness.async_support import OperationCancelled, await_cancellable
from agent_harness.rag.artifacts import BGE_SHA256, BGE_SIZE, file_hash
from agent_harness.rag.schema import Evidence


LOOPBACK = "127.0.0.1"


def _available_port() -> int:
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        return listener.getsockname()[1]


class LlamaReranker:
    def __init__(self, port: int, key: str, process: subprocess.Popen, *, timeout: float = 15.0):
        self._url = f"http://{LOOPBACK}:{port}"
        self._headers = {"Authorization": f"Bearer {key}"}
        self._process = process
        self._timeout = timeout

    def wait_until_ready(self, *, timeout: float = 45.0) -> None:
        deadline = monotonic() + timeout
        with httpx.Client(base_url=self._url, headers=self._headers, timeout=0.5, trust_env=False) as client:
            while monotonic() < deadline and self._process.poll() is None:
                try:
                    response = client.get("/v1/models")
                    if response.is_success:
                        return
                except httpx.RequestError:
                    pass
                sleep(0.1)
        if self._process.poll() is not None:
            raise OSError(f"llama-server exited during startup (exit {self._process.returncode}).")
        raise OSError("llama-server did not become ready within the startup timeout.")

    def score(self, query: str, units: tuple[Evidence, ...], *, cancel_event: Event | None = None) -> list[float]:
        signal = cancel_event if cancel_event is not None else Event()
        if signal.is_set():
            raise InterruptedError("Local reranking cancelled.")
        if not units:
            return []
        if self._process.poll() is not None:
            raise OSError("Local reranker is unavailable.")
        payload = {"query": query, "documents": [f"{unit.title}\n{unit.location}\n{unit.text}" for unit in units],
                   "top_n": len(units)}
        try:
            scores = asyncio.run(await_cancellable(lambda: self._request(payload, len(units)), cancel_event=signal))
        except OperationCancelled as error:
            raise InterruptedError("Local reranking cancelled.") from error
        if signal.is_set():
            raise InterruptedError("Local reranking cancelled.")
        return scores

    async def _request(self, payload: dict, size: int) -> list[float]:
        try:
            async with asyncio.timeout(self._timeout), httpx.AsyncClient(
                base_url=self._url, headers=self._headers, trust_env=False,
            ) as client:
                response = await client.post("/v1/rerank", json=payload)
                response.raise_for_status()
                rows = response.json()["results"]
                scores = {}
                for row in rows:
                    index, score = row["index"], row["relevance_score"]
                    if (type(index) is not int or index not in range(size) or index in scores
                            or type(score) not in (int, float) or not math.isfinite(score)):
                        raise ValueError("Invalid local reranker result.")
                    scores[index] = score
                if len(scores) != size:
                    raise ValueError("Local reranker did not score every candidate.")
                return [scores[index] for index in range(size)]
        except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, OverflowError) as error:
            raise OSError("Local reranking request failed.") from error


@contextmanager
def local_bge_reranker(executable: Path, model: Path):
    if not model.is_file() or model.stat().st_size != BGE_SIZE or file_hash(model) != BGE_SHA256:
        raise ValueError(f"Missing or modified BGE model: {model}. Run examples/prepare_mlx.py.")
    port, key = _available_port(), secrets.token_urlsafe(32)
    env = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR") if name in os.environ}
    env["LLAMA_API_KEY"] = key
    process = subprocess.Popen(
        [str(executable.resolve()), "--model", str(model.resolve()), "--host", LOOPBACK,
         "--port", str(port), "--offline", "--no-webui", "--reranking", "--pooling", "rank",
         "--ctx-size", "8192", "--parallel", "1", "--n-gpu-layers", "99",
         "--batch-size", "2048", "--ubatch-size", "2048"],
        env=env,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        reranker = LlamaReranker(port, key, process)
        reranker.wait_until_ready()
        yield reranker
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
