"""Fetch only pinned ModelScope model artifacts into a verified local cache."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage
from tempfile import NamedTemporaryFile
from threading import Event
from time import monotonic
from urllib.parse import urlencode
from urllib.request import urlopen

from agent_harness.rag.artifacts import BGE_FILENAME, BGE_SHA256, BGE_SIZE, model_manifest


BGE_REVISION = "d49f7d400a3f5fa38ebd1ffe116b2ef15ffefbc2"


@dataclass(frozen=True)
class Artifact:
    path: Path
    url: str
    size: int
    digest: str


class PreparationError(Exception):
    def __init__(self, code: str, message: str, *, missing_bytes: int | None = None):
        super().__init__(message)
        self.code = code
        self.missing_bytes = missing_bytes


def modelscope_url(repo: str, revision: str, filename: str) -> str:
    query = urlencode({"Revision": revision, "FilePath": filename})
    return f"https://modelscope.cn/api/v1/models/{repo}/repo?{query}"


def model_artifacts(root: Path, *, mlx_reranker: bool = False) -> list[Artifact]:
    jobs = [
        Artifact(root / spec["directory"] / filename, modelscope_url(spec["repo"], spec["revision"], filename),
                 expected["bytes"], expected["sha256"])
        for name, spec in model_manifest().items() if name == "embedding" or mlx_reranker
        for filename, expected in spec["files"].items()
    ]
    if not mlx_reranker:
        jobs.append(Artifact(root / BGE_FILENAME, modelscope_url("gpustack/bge-reranker-v2-m3-GGUF",
                                                               BGE_REVISION, BGE_FILENAME),
                             BGE_SIZE, BGE_SHA256))
    return jobs


def check_cancelled(cancel: Event) -> None:
    if cancel.is_set():
        raise InterruptedError("Model preparation cancelled.")


def size_matches(artifact: Artifact) -> bool:
    try:
        return artifact.path.is_file() and artifact.path.stat().st_size == artifact.size
    except OSError:
        return False


def verified(artifact: Artifact, cancel: Event) -> bool:
    if not size_matches(artifact):
        return False
    digest = sha256()
    try:
        with artifact.path.open("rb") as stream:
            for block in iter(lambda: stream.read(1048576), b""):
                check_cancelled(cancel)
                digest.update(block)
    except InterruptedError:
        raise
    except OSError:
        return False
    return digest.hexdigest() == artifact.digest


def download(artifact: Artifact, cancel: Event, progress: Callable[[int], None]) -> None:
    check_cancelled(cancel)
    temporary = None
    total = 0
    digest = sha256()
    deadline = monotonic() + 1800
    try:
        artifact.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=artifact.path.parent, prefix=f".{artifact.path.name}.",
                                suffix=".part", delete=False) as stream:
            temporary = Path(stream.name)
            with urlopen(artifact.url, timeout=10) as response:
                while True:
                    check_cancelled(cancel)
                    if monotonic() > deadline:
                        raise TimeoutError
                    block = response.read(1048576)
                    if not block:
                        break
                    total += len(block)
                    if total > artifact.size:
                        raise PreparationError("integrity_failed", "The downloaded model failed integrity verification.")
                    stream.write(block)
                    digest.update(block)
                    progress(total)
        check_cancelled(cancel)
        if total != artifact.size or digest.hexdigest() != artifact.digest:
            raise PreparationError("integrity_failed", "The downloaded model failed integrity verification.")
        temporary.replace(artifact.path)
    except InterruptedError:
        raise
    except OSError as error:
        raise PreparationError("download_failed", "Could not fetch or save a model file. Check the connection and local storage.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def prepare_artifacts(artifacts: list[Artifact], root: Path, cancel: Event,
                      report: Callable[..., None], *, confirmed_bytes: int) -> None:
    report(stage="checking")
    missing = [artifact for artifact in artifacts if not verified(artifact, cancel)]
    check_cancelled(cancel)
    total = sum(artifact.size for artifact in missing)
    if total > confirmed_bytes:
        raise PreparationError("confirmation_required", "Some cached files failed verification. Confirm the revised download size.",
                               missing_bytes=total)
    if total:
        root.mkdir(parents=True, exist_ok=True)
        if disk_usage(root).free < total:
            raise PreparationError("disk_full", "There is not enough disk space for the required model files.")
    received = 0
    for artifact in missing:
        report(stage="downloading", downloaded_bytes=received, total_bytes=total)
        download(artifact, cancel, lambda count: report(downloaded_bytes=received + count))
        received += artifact.size
    report(stage="verifying", downloaded_bytes=total, total_bytes=total)
    check_cancelled(cancel)
    if not all(verified(artifact, cancel) for artifact in missing):
        raise PreparationError("integrity_failed", "A cached model failed integrity verification.")
