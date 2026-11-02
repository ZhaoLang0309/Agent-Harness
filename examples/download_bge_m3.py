"""Download pinned official weights; subsequent experiment workers are offline."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode


REPO = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
MODELSCOPE_REVISION = "e44369c5623cc146f016da906583db4ee0e3488d"
WEIGHT_SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"
WEIGHT_BYTES = 2271145830
RANGE_BYTES = 32 * 1024 * 1024
FILES = ["config.json", "config_sentence_transformers.json", "modules.json", "sentence_bert_config.json",
         "1_Pooling/config.json", "sentencepiece.bpe.model", "special_tokens_map.json", "tokenizer.json",
         "tokenizer_config.json", "pytorch_model.bin"]
EXPECTED_HASHES = dict(zip(FILES, [
    "26159e7ad065073448460117eb24b7a4572f6f4e78eadff65dc0a11c052449fa",
    "1eef72430e7194a1e59680e635aed81ffa083f05668dbc5bb1c56c04c0999c38",
    "84e40c8e006c9b1d6c122e02cba9b02458120b5fb0c87b746c41e0207cf642cf",
    "eb9b44b13c0f52a3b3685c3b1cbdea1ba8b04bea123b98f61610048940776eb1",
    "e54c164a07274f2eb45bb724f54a79d1efcc90c41573887cd9a29aeee0597352",
    "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835",
    "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08",
    "a62b2b6784f990259fddef5f16388693a8043be4f69179e6a5257eeb3f9abac4",
    WEIGHT_SHA256,
], strict=True))


def download_url(source: str, name: str) -> str:
    if source == "modelscope":
        query = urlencode({"Revision": MODELSCOPE_REVISION, "FilePath": name})
        return f"https://modelscope.cn/api/v1/models/{REPO}/repo?{query}"
    return f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def download_ranges(url: str, path: Path, *, size: int, workers: int) -> None:
    """Bounded official-URL transfers; validate ranges before atomic publication."""
    parts = path.with_name(path.name + ".ranges")
    parts.mkdir(exist_ok=True)
    count = (size + RANGE_BYTES - 1) // RANGE_BYTES

    def transfer(index: int) -> Path:
        start = index * RANGE_BYTES
        end = min(size, start + RANGE_BYTES) - 1
        part = parts / str(index)
        expected = f"bytes {start}-{end}/{size}"
        headers = parts / f"{index}.headers"
        # Reuse only a segment with its matching response-range record.
        if part.exists() and headers.exists() and part.stat().st_size == end - start + 1:
            ranges = re.findall(r"^content-range:\s*(.*?)\s*$", headers.read_text(), re.I | re.M)
            if ranges and ranges[-1] == expected:
                return part
        temporary = parts / f"{index}.tmp"
        subprocess.run(["curl", "--http1.1", "--fail", "--location", "--silent", "--show-error",
                        "--retry", "2", "--retry-all-errors", "--connect-timeout", "20", "--max-time", "1800",
                        "--range", f"{start}-{end}", "--max-filesize", str(end - start + 1),
                        "--dump-header", str(headers), "--output", str(temporary), url], check=True)
        ranges = re.findall(r"^content-range:\s*(.*?)\s*$", headers.read_text(), re.I | re.M)
        if not ranges or ranges[-1] != expected or temporary.stat().st_size != end - start + 1:
            raise ValueError(f"Invalid download range {index}; refusing to assemble weights.")
        temporary.replace(part)
        print(f"Verified download segment {index + 1}/{count}", flush=True)
        return part

    with ThreadPoolExecutor(max_workers=workers) as executor:
        segments = list(executor.map(transfer, range(count)))
    temporary = path.with_name(path.name + ".assembled")
    digest = hashlib.sha256()
    with temporary.open("wb") as output:
        for segment in segments:
            with segment.open("rb") as source:
                for block in iter(lambda: source.read(1048576), b""):
                    output.write(block)
                    digest.update(block)
    if temporary.stat().st_size != size or digest.hexdigest() != WEIGHT_SHA256:
        raise ValueError("Assembled weights do not match the official SHA-256.")
    temporary.replace(path)
    # Keep range receipts until the verified complete file has been published.
    for segment in segments:
        segment.unlink()
        segment.with_name(segment.name + ".headers").unlink()
    parts.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/models/bge-m3"))
    parser.add_argument("--transport", choices=["hub", "curl"], default="hub",
                        help="Use curl HTTP/1.1 when the Hub client's TLS transport is unavailable.")
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=1,
                        help="Bounded curl weight range transfers; default single connection.")
    parser.add_argument("--source", choices=["huggingface", "modelscope"], default="huggingface")
    args = parser.parse_args(argv)
    if args.source == "modelscope" and args.transport != "curl":
        parser.error("The ModelScope source requires --transport curl.")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    if args.transport == "hub":
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=REPO, revision=REVISION, local_dir=args.output,
                          allow_patterns=FILES, token=False, max_workers=2)
    else:
        for name in FILES:
            path = args.output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file() and file_hash(path) == EXPECTED_HASHES[name]:
                continue
            temporary = path.with_name(path.name + ".part")
            print(f"Downloading {name}", flush=True)
            if name == "pytorch_model.bin" and args.workers > 1:
                download_ranges(download_url(args.source, name), path,
                                size=WEIGHT_BYTES, workers=args.workers)
                continue
            subprocess.run(["curl", "--http1.1", "--fail", "--location", "--silent", "--show-error",
                            "--retry", "2", "--connect-timeout", "20", "--max-time", "1800",
                            "--continue-at", "-", "--output", str(temporary),
                            download_url(args.source, name)], check=True)
            temporary.replace(path)
    files = {name: {"sha256": file_hash(args.output / name), "bytes": (args.output / name).stat().st_size}
             for name in FILES}
    if any(files[name]["sha256"] != EXPECTED_HASHES[name] for name in FILES):
        raise ValueError("Model files do not match the pinned official SHA-256 values.")
    record = {"repo": REPO, "revision": REVISION, "transport": args.transport, "download_workers": args.workers,
              "download_source": args.source,
              "source_revision": MODELSCOPE_REVISION if args.source == "modelscope" else REVISION,
              "downloaded_at": datetime.now(timezone.utc).isoformat(),
              "files": files, "notice": "Official PyTorch weights; loaded with weights_only=True and trust_remote_code=False."}
    (args.output / "artifact.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"Pinned local artifact: {args.output}; {sum(f['bytes'] for f in files.values())} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
