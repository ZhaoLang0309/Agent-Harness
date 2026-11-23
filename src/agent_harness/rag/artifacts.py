"""Pinned ModelScope artifacts, shared by preparation and offline loading."""

from hashlib import sha256
import json
from pathlib import Path


BGE_FILENAME = "bge-reranker-v2-m3-Q4_K_M.gguf"
BGE_SHA256 = "e186a244ed455b4ab66ec64339ce7427a6ae13f5c0b5e544de96e50f0f8b3673"
BGE_SIZE = 438376864


def model_manifest() -> dict:
    return json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))["models"]


def file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_models(root: Path, *, names: tuple[str, ...] | None = None) -> dict[str, Path]:
    paths = {}
    manifest = model_manifest()
    for name in manifest if names is None else names:
        spec = manifest[name]
        directory = root / spec["directory"]
        for filename, expected in spec["files"].items():
            path = directory / filename
            if not path.is_file() or path.stat().st_size != expected["bytes"] or file_hash(path) != expected["sha256"]:
                raise ValueError(f"Missing or modified {name} artifact: {filename}. Run examples/prepare_mlx.py.")
        paths[name] = directory.resolve()
    return paths
