"""Parse one browser-selected text source into immutable, line-located evidence."""

from hashlib import sha256
from pathlib import PurePath

from agent_harness.rag.schema import Corpus, Evidence


MAX_IMPORT_BYTES = 256 * 1024


class DocumentInputError(ValueError):
    """A local document was rejected before indexing."""


def imported_corpus(filename: str, data: bytes, index_identity: str) -> Corpus:
    if (not filename or len(filename) > 200 or filename != PurePath(filename).name
            or "\\" in filename or not filename.isprintable()
            or PurePath(filename).suffix.lower() not in {".txt", ".md"}):
        raise DocumentInputError("Choose a .txt or .md file with a valid filename.")
    if len(data) > MAX_IMPORT_BYTES:
        raise DocumentInputError("The file exceeds 256 KiB.")
    try:
        lines = data.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        raise DocumentInputError("Save the file as UTF-8 and try again.") from None
    if b"\x00" in data:
        raise DocumentInputError("Choose a text file.")
    version = sha256(data).hexdigest()
    units = []
    block = []
    start = 0
    length = 0

    def flush():
        if block:
            end = start + len(block) - 1
            identity = sha256(f"{version}:{filename}:{start}:{end}".encode()).hexdigest()
            units.append(Evidence(id=f"E{identity[:16]}", source_id=f"upload-{version[:16]}",
                                  title=filename, url=None, version=version,
                                  location=f"Lines {start}–{end}", text="\n".join(block)))
            block.clear()

    for number, line in enumerate(lines, 1):
        if len(line) > 2400:
            raise DocumentInputError("A line exceeds 2,400 characters. Split it and try again.")
        if not line.strip() or (block and length + len(line) + 1 > 2400):
            flush()
            length = 0
        if line.strip():
            if not block:
                start = number
            block.append(line)
            length += len(line) + 1
    flush()
    if not units:
        raise DocumentInputError("The document contains no text.")
    if len(units) > 4096:
        raise DocumentInputError("The document contains too many sections.")
    fingerprint = sha256(f"{index_identity}:{filename}:{version}".encode()).hexdigest()
    return Corpus(fingerprint, tuple(units))
