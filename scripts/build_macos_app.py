"""Compile the native macOS launcher and assemble its app bundle."""

import argparse
from pathlib import Path
import plistlib
import subprocess
from tempfile import TemporaryDirectory
import tomllib


ROOT = Path(__file__).resolve().parents[1]


def build_app(destination: Path, *, version: str, debug: bool = False) -> Path:
    contents = destination / "Contents"
    binary = contents / "MacOS" / "AgentHarness"
    binary.parent.mkdir(parents=True, exist_ok=False)
    (contents / "Resources").mkdir()
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleDisplayName": "Agent Harness",
        "CFBundleExecutable": binary.name,
        "CFBundleIdentifier": "org.agentharness.desktop",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "Agent Harness",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "26.0",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "NSHighResolutionCapable": True,
    }))
    with TemporaryDirectory(prefix="harness-swift-") as cache:
        command = ["/usr/bin/swiftc", "-target", "arm64-apple-macosx26.0",
                   "-module-cache-path", cache, "-O",
                   str(ROOT / "desktop" / "macos" / "AgentHarness.swift"), "-o", str(binary)]
        if debug:
            command.extend(["-D", "DEBUG"])
        subprocess.run(command, check=True)
    return binary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "Agent Harness.app")
    parser.add_argument("--debug", action="store_true")
    options = parser.parse_args()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    build_app(options.output, version=version, debug=options.debug)
    print(options.output.resolve())
