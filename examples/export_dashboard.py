"""Export a presentation snapshot for a selected commit, without running the Agent."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

from agent_harness.web.dashboard import load_snapshot, stamp_snapshot


def export(project: Path, revision: str, catalog: Path | None, output: Path):
    if output.exists():
        raise FileExistsError("Choose a new snapshot filename; existing snapshots are not overwritten.")
    def git(*arguments):
        return subprocess.run(["git", "-C", str(project), *arguments], check=True,
                              capture_output=True, text=True).stdout.strip()
    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}")
    files = set(git("ls-tree", "-r", "--name-only", commit).splitlines())
    data = stamp_snapshot(load_snapshot(catalog), commit, files,
                          datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    print(f"Snapshot exported for {commit[:7]}: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--catalog", type=Path, help="Reviewed presentation catalog; defaults to packaged content.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    export(args.project, args.revision, args.catalog, args.output)
