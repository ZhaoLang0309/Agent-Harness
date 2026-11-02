"""Download the two selected MLX models from pinned ModelScope revisions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from urllib.parse import urlencode

from agent_harness.rag.artifacts import file_hash, model_manifest, verify_models


def prepare(root: Path):
    jobs = []
    for spec in model_manifest().values():
        for name, expected in spec["files"].items():
            jobs.append((spec, name, expected))

    def download(job):
        spec, name, expected = job
        path = root / spec["directory"] / name
        if path.is_file() and file_hash(path) == expected["sha256"]:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".part")
        query = urlencode({"Revision": spec["revision"], "FilePath": name})
        url = f"https://modelscope.cn/api/v1/models/{spec['repo']}/repo?{query}"
        print(f"Downloading {spec['directory']}/{name}", flush=True)
        subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "2",
                        "--connect-timeout", "20", "--max-time", "1800", "--output", str(temporary), url], check=True)
        if temporary.stat().st_size != expected["bytes"] or file_hash(temporary) != expected["sha256"]:
            raise ValueError(f"Downloaded artifact failed integrity check: {name}")
        temporary.replace(path)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(download, jobs))
    verify_models(root)
    print(f"Verified both local models: {root.resolve()}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".local-knowledge/models/mlx"))
    prepare(parser.parse_args().output)
