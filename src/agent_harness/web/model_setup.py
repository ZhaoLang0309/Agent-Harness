"""Local model settings owned by the browser application's composition root."""

import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


API_KEY_LIMIT = 512


def normalize_key(value: str) -> str:
    key = value.strip()
    if not key or len(key) > API_KEY_LIMIT or any(not ch.isprintable() or ch.isspace() for ch in key):
        raise ValueError("Enter a DeepSeek API key without spaces.")
    return key


class ModelSetup:
    def __init__(self, data_dir: Path, *, external_key: str | None, model: str) -> None:
        self._path = data_dir / "credentials" / "deepseek"
        self.managed = not external_key
        self.model = model
        self.api_key = external_key or self._read_key()

    def _read_key(self) -> str | None:
        try:
            fd = os.open(self._path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, encoding="utf-8") as stream:
                mode = os.fstat(stream.fileno()).st_mode
                if not stat.S_ISREG(mode) or mode & 0o077:
                    return None
                return normalize_key(stream.read(API_KEY_LIMIT + 2))
        except (OSError, ValueError):
            return None

    @property
    def configured(self) -> bool:
        return self.api_key is not None

    def public_state(self) -> dict:
        return {"configured": self.configured, "managed": self.managed, "model": self.model}

    def save(self, api_key: str) -> None:
        if not self.managed:
            raise ValueError("Update the model credential in the environment or workspace .env.")
        key = normalize_key(api_key)
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(key + "\n")
            temporary.replace(self._path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.api_key = key
