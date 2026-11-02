"""Prepare user-local GDUT snapshots. Fetches public pages, never a model API."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request

from agent_harness.rag.sources import html_article, load_corpus


SOURCES = (
    ("P1", "广东工业大学服务器托管管理办法(试行）", "https://nic.gdut.edu.cn/info/1005/2653.htm", "policy"),
    ("S1", "新VPN教工使用说明", "https://nic.gdut.edu.cn/info/1210/2686.htm", "procedure"),
    ("S2", "新VPN二次认证动态令牌初次绑定操作指引", "https://nic.gdut.edu.cn/info/1210/2693.htm", "procedure"),
    ("S3", "新VPN本地登录使用FAQ", "https://nic.gdut.edu.cn/info/1210/2694.htm", "faq"),
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/gdut"))
    parser.add_argument("--html-dir", type=Path, help="Use previously saved P1.html/S1.html/S2.html/S3.html without network.")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("Output already exists; choose a new version directory.")
    records, prepared, capture = [], {}, []
    for key, title, url, kind in SOURCES:
        if args.html_dir:
            data = (args.html_dir / f"{key}.html").read_bytes()
        else:
            request = urllib.request.Request(url, headers={"User-Agent": "Agent-Harness local source preparation"})
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.url != url:
                    raise ValueError("Unexpected redirect; inspect the public source manually.")
                data = response.read(1048577)
        if len(data) > 1048576:
            raise ValueError("Source HTML exceeds one MiB.")
        text, warnings = html_article(data.decode("utf-8"))
        prepared[f"{key}.txt"] = text
        records.append({"id": key, "title": title, "url": url, "kind": kind,
                        "file": f"{key}.txt", "sha256": hashlib.sha256(text.encode()).hexdigest()})
        capture.append({"id": key, "url": url, "html_sha256": hashlib.sha256(data).hexdigest(),
                        "warnings": warnings})
        prepared[f"{key}.html"] = data
    args.output.mkdir(parents=True)
    for name, content in prepared.items():
        (args.output / name).write_bytes(content if isinstance(content, bytes) else content.encode())
    manifest = args.output / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "sources": records}, ensure_ascii=False, indent=2))
    (args.output / "capture.json").write_text(json.dumps({"captured_at": datetime.now(timezone.utc).isoformat(),
        "sources": capture, "notice": "Public references; redistribution license not established. Text-only baseline; no OCR."},
        ensure_ascii=False, indent=2))
    corpus = load_corpus(manifest)
    print(f"Prepared {len(records)} sources, {len(corpus.evidence)} evidence units: {manifest}")
    print(f"Corpus fingerprint: {corpus.fingerprint}")
    for item in capture:
        for warning in item["warnings"]:
            print(f"Source review {item['id']}: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
