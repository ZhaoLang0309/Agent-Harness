"""Pinned ModelScope artifacts, shared by preparation and offline loading."""

from hashlib import sha256
import json
from pathlib import Path


def model_manifest() -> dict:
    return json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))["models"]


def file_hash(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_models(root: Path) -> dict[str, Path]:
    paths = {}
    for name, spec in model_manifest().items():
        directory = root / spec["directory"]
        for filename, expected in spec["files"].items():
            path = directory / filename
            if not path.is_file() or path.stat().st_size != expected["bytes"] or file_hash(path) != expected["sha256"]:
                raise ValueError(f"Missing or modified {name} artifact: {filename}. Run examples/prepare_mlx.py.")
        paths[name] = directory.resolve()
    return paths
