"""Build the unsigned Apple Silicon Agent Harness installer candidate."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import tomllib

from build_macos_app import build_app


ROOT = Path(__file__).resolve().parents[1]
PYTHON_VERSION = "3.13.14"
LLAMA_VERSION = "b10976"
LLAMA_SHA256 = "a85c95ca6f5aa38c32f8ad470dba2b660e861f05a30d681b77e2bbe3bb2f5dab"
PACKAGE_ID = "org.agentharness.runtime"


def run(*args, **options):
    subprocess.run(args, cwd=ROOT, check=True, **options)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stage_runtime(destination: Path, work: Path, archive: Path, uv: str, *, offline: bool) -> None:
    python = Path(subprocess.check_output(
        [uv, "python", "find", "--managed-python", PYTHON_VERSION], cwd=ROOT, text=True).strip()).resolve()
    prefix = Path(subprocess.check_output(
        [python, "-I", "-c", "import sys; print(sys.base_prefix)"], text=True).strip())
    venv = work / "venv"
    wheel_dir = work / "wheel"
    build_env = os.environ | {"UV_PROJECT_ENVIRONMENT": str(venv)}
    network = ("--offline",) if offline else ()
    run(uv, "build", *network, "--wheel", "--out-dir", wheel_dir)
    run(uv, "sync", *network, "--locked", "--no-install-project", "--no-dev",
        "--extra", "ui", "--extra", "rag", "--extra", "rag-mlx", "--python", python, env=build_env)
    wheel, = wheel_dir.glob("*.whl")
    run(uv, "pip", "install", "--offline", "--no-deps", "--python", venv / "bin/python", wheel)
    run(uv, "pip", "check", "--python", venv / "bin/python")

    bundle_python = destination / "python"
    shutil.copytree(prefix, bundle_python, symlinks=True)
    site = Path("lib/python3.13/site-packages")
    shutil.copytree(venv / site, bundle_python / site, dirs_exist_ok=True, symlinks=True)

    with tarfile.open(archive, "r:gz") as artifact:
        artifact.extractall(work, filter="data")
    upstream = work / f"llama-{LLAMA_VERSION}"
    llama = destination / "llama"
    llama.mkdir()
    for path in [upstream / "llama-server", upstream / "LICENSE", *upstream.glob("*.dylib")]:
        if path.is_symlink():
            (llama / path.name).symlink_to(path.readlink())
        else:
            shutil.copy2(path, llama / path.name)


def build(archive: Path, output: Path, *, offline: bool) -> Path:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("Build this installer on Apple Silicon macOS.")
    if int(platform.mac_ver()[0].split(".")[0]) < 26:
        raise ValueError("This installer candidate targets macOS 26 or later.")
    uv = shutil.which("uv")
    if uv is None:
        raise ValueError("uv is required on the build machine.")
    if sha256(archive) != LLAMA_SHA256:
        raise ValueError(f"Use the official llama.cpp {LLAMA_VERSION} macOS arm64 archive with the pinned SHA-256.")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    package = output / f"agent-harness-desktop-{version}-macos-arm64.pkg"
    if package.exists():
        raise FileExistsError(f"Choose an output directory without {package.name}.")
    output.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="agent-harness-pkg-") as directory:
        work = Path(directory)
        payload = work / "payload"
        app = payload / "Applications/Agent Harness.app"
        build_app(app, version=version)
        stage_runtime(app / "Contents/Resources/runtime", work, archive, uv, offline=offline)
        launcher = payload / "usr/local/bin/agent-harness-ui"
        launcher.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "scripts/macos-agent-harness-ui", launcher)
        launcher.chmod(0o755)
        env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
        run(launcher, "--help", env=env)
        run(launcher, "--browser", "--help", env=env)
        component = work / "runtime.pkg"
        run("/usr/bin/pkgbuild", "--root", payload, "--identifier", PACKAGE_ID,
            "--version", version, "--install-location", "/", component)
        requirements = work / "requirements.plist"
        requirements.write_bytes(plistlib.dumps({"arch": ["arm64"], "os": ["26.0"]}))
        candidate = work / package.name
        run("/usr/bin/productbuild", "--product", requirements, "--package", component, candidate)
        shutil.copy2(candidate, package)
    return package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llama-archive", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--output", default=ROOT / "dist", type=lambda value: Path(value).resolve())
    parser.add_argument("--allow-downloads", action="store_true", help="Allow uv to fetch build dependencies.")
    options = parser.parse_args()
    package = build(options.llama_archive, options.output, offline=not options.allow_downloads)
    print(f"{sha256(package)}  {package}")
