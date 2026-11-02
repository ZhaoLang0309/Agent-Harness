"""Bounded local manifest loading and structure-preserving extraction."""

import hashlib
import re
from pathlib import Path

from agent_harness.rag.schema import Corpus, Evidence, Manifest


def html_article(html: str) -> tuple[str, list[str]]:
    """Extract GDUT's article container; never use navigation as fallback content."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    article = soup.select_one(".v_news_content")
    if article is None:
        raise ValueError("Expected article container is missing.")
    warnings = []
    for link in article.select("a[href]"):
        visible, target = link.get_text(strip=True), link["href"]
        if visible.startswith(("http://", "https://")) and visible.rstrip("/") != target.rstrip("/"):
            warnings.append(f"Link text {visible} differs from target {target}.")
    for item in article.select("script, style, img"):
        item.decompose()
    for item in article.select("br"):
        item.replace_with("\n")
    for item in article.select("p, div, li, h1, h2, h3, h4, h5, tr"):
        item.append("\n")
    lines = [line.strip() for line in article.get_text().replace("\xa0", " ").splitlines()]
    return "\n".join(line for line in lines if line), warnings


def extract_units(text: str, *, kind: str) -> list[tuple[str, str]]:
    """Keep clause lists or complete platform/FAQ sections, including shared preamble."""
    if kind not in {"policy", "procedure", "faq"}:
        raise ValueError("Unknown source kind.")
    units, body, preamble = [], [], []
    chapter, section = "", "Full procedure"

    def flush():
        if body:
            content = "\n".join(preamble + body).strip()
            if len(content) > 16000:
                raise ValueError("Evidence unit exceeds 16000 characters; split the source explicitly.")
            units.append((" / ".join(filter(None, [chapter, section])), content))
            body.clear()

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if kind == "policy" and re.match(r"^第[一二三四五六七八九十百]+章", line):
            flush()
            chapter = line
        elif (kind == "policy" and re.match(r"^第[一二三四五六七八九十百]+条", line)) or (
            kind != "policy" and re.match(r"^[一二三四五六七八九十]+[、．.]", line)
        ):
            flush()
            section = line if kind != "policy" else re.match(r"^第[^条]+条", line)[0]
            body.append(line)
        elif not body and not units and kind != "policy" and not re.match(r"^\d+[.．、]", line):
            preamble.append(line)
        elif kind == "policy" and section == "Full procedure":
            continue
        else:
            body.append(line)
    flush()
    if not units and preamble:
        units.append((section, "\n".join(preamble)))
    if not units:
        raise ValueError("Source contains no evidence units.")
    return units


def load_corpus(manifest_path: Path) -> Corpus:
    root = manifest_path.resolve().parent
    if manifest_path.stat().st_size > 65536:
        raise ValueError("Manifest is too large.")
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    if len({s.id for s in manifest.sources}) != len(manifest.sources):
        raise ValueError("Duplicate source IDs.")
    evidence, total = [], 0
    for source in manifest.sources:
        relative = Path(source.file)
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Source must be a local file inside the manifest directory.")
        if path.stat().st_size > 262144:
            raise ValueError("Source is too large.")
        data = path.read_bytes()
        total += len(data)
        if total > 4194304:
            raise ValueError("Corpus exceeds four MiB.")
        version = hashlib.sha256(data).hexdigest()
        if version != source.sha256:
            raise ValueError(f"Source hash mismatch: {source.id}.")
        for index, (location, text) in enumerate(extract_units(data.decode("utf-8"), kind=source.kind)):
            identity = f"{source.id}:{version}:{index}:{location}"
            evidence.append(Evidence(id="E" + hashlib.sha256(identity.encode()).hexdigest()[:16],
                                     source_id=source.id, title=source.title, url=source.url,
                                     version=version, location=location, text=text))
    if len(evidence) > 4096:
        raise ValueError("Too many evidence units.")
    identity = manifest.model_dump_json() + "\n" + "\n".join(unit.model_dump_json() for unit in evidence)
    fingerprint = hashlib.sha256(identity.encode()).hexdigest()
    return Corpus(fingerprint, tuple(evidence))
