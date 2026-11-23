"""Prepare the pinned local embedding and reranking models."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

from agent_harness.rag.artifacts import BGE_FILENAME, BGE_SHA256, BGE_SIZE, file_hash, model_manifest


BGE_REVISION = "d49f7d400a3f5fa38ebd1ffe116b2ef15ffefbc2"


def modelscope_url(repo: str, revision: str, filename: str) -> str:
    query = urlencode({"Revision": revision, "FilePath": filename})
    return f"https://modelscope.cn/api/v1/models/{repo}/repo?{query}"


def matches(path: Path, size: int, digest: str) -> bool:
    return path.is_file() and path.stat().st_size == size and file_hash(path) == digest


def download(job: tuple[Path, str, int, str]) -> None:
    path, url, size, digest = job
    if matches(path, size, digest):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".part", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        print(f"Downloading {path.name}", flush=True)
        try:
            subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "2",
                            "--connect-timeout", "20", "--max-time", "1800", "--output", str(temporary), url],
                           check=True)
        except subprocess.CalledProcessError as error:
            raise OSError(f"Download failed for {path.name} (curl exit {error.returncode}). "
                          "Check the ModelScope connection and run this command again.") from error
        if not matches(temporary, size, digest):
            raise ValueError(f"Downloaded artifact failed integrity check: {path.name}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare(root: Path, *, mlx_reranker: bool = False) -> None:
    jobs = []
    for name, spec in model_manifest().items():
        if name != "embedding" and not mlx_reranker:
            continue
        for filename, expected in spec["files"].items():
            url = modelscope_url(spec["repo"], spec["revision"], filename)
            jobs.append((root / spec["directory"] / filename, url, expected["bytes"], expected["sha256"]))
    if not mlx_reranker:
        url = modelscope_url("gpustack/bge-reranker-v2-m3-GGUF", BGE_REVISION, BGE_FILENAME)
        jobs.append((root / BGE_FILENAME, url, BGE_SIZE, BGE_SHA256))

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(download, jobs))
    print(f"Verified local RAG models: {root.resolve()}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/models/mlx"))
    parser.add_argument("--mlx-reranker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        prepare(args.output, mlx_reranker=args.mlx_reranker)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
