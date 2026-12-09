# CLI Installation and Reproducible Demonstrations

The optional async path now accepts --async, --stream, --mcp-config PATH, and
repeated --instruction-file PATH for both commands. Default sync behavior is
preserved. Source distributions also contain examples/mcp_server.py, used by
offline integration checks. See [Tool Integrations](tool-integrations.md) for
configuration, ownership, and a model-free MCP example.

The P10 foundation checkpoint passes 590 offline tests in the checkout and
from an extracted source distribution against its rebuilt wheel in a fresh
non-editable environment. Four help commands work outside the checkout, and
all 37 installed packages pass dependency consistency checks. No real model
API or remote CI was run. This supersedes the historical counts below.

## Installation

The foundation consolidation checkpoint has 640 passing offline tests in both
checkout and rebuilt-source/installed-wheel setups. The package root supplies a
supported application API; python -m agent_harness adds a fifth outside-checkout
help check. CI now rebuilds from the source archive and tests that installed
wheel. Runtime configuration depends directly on python-dotenv. Remote CI and
real provider calls remain unverified; see [Foundation Consolidation](foundation-refactor.md).

I1 adds --max-tool-recoveries N and examples/recovery_drill.py. All 630 tests
pass in both the checkout and the rebuilt-source/independently-installed-wheel
setup. The seven drill scenarios run without model credentials, including from
the source distribution. See [Bounded Tool Recovery](tool-recovery.md).

Use Python 3.13 or newer on a POSIX system. The current Bash process management and console approval paths use POSIX APIs; Windows support has not been established.

From the repository or an extracted source distribution:

```bash
uv sync --locked
uv run --locked agent-harness --help
uv run --locked agent-harness run --help
uv run --locked agent-harness chat --help
```

The installed command maps directly to `agent_harness.cli:main`. The module entry point `python -m agent_harness.cli` remains available. Help exits before loading credentials or creating a model client.

For a live task, copy `.env.example` to a local `.env`, set your own DEEPSEEK_API_KEY, and optionally select DEEPSEEK_MODEL. The CLI reads `.env` from the current process directory, independently of `--workspace`. Ordinary run/chat tasks can request the provider and execute local tools; fixture generation and offline tests do not.

## Distribution Checks

### Apple Silicon desktop installer candidate

The unsigned macOS candidate targets arm64 on macOS 26 or later. It bundles
CPython 3.13.14, the locked UI and retrieval dependencies, and llama.cpp
`b10976`. The installer places `Agent Harness.app` in `/Applications` and
bundles the Python runtime inside the app. The `/usr/local/bin/agent-harness-ui`
command opens the app. Pass `--browser` to start the browser interface explicitly.
User state remains in `~/.local/state/agent-harness/ui`. Prepare optional hybrid
search weights in the knowledge library after installation.

Build from the checkout on Apple Silicon with the managed Python installed and
the official [llama.cpp arm64 archive](https://github.com/ggml-org/llama.cpp/releases/tag/b10976)
available locally. The builder verifies the published archive digest.

```sh
python3 scripts/build_macos_distribution.py --llama-archive /path/to/llama-b10976-bin-macos-arm64.tar.gz
```

Builds use the local cache by default. Add `--allow-downloads` on the build machine
to fetch the locked dependencies when needed. The builder prints the package path
and SHA-256. Public distribution requires a signed and notarized package and an
Installer transaction on a clean target.

From a source checkout, a development bundle can use the existing virtual
environment. Choose an output path that does not exist:

```sh
uv sync --locked --extra ui
.venv/bin/python scripts/build_macos_app.py --output 'dist/Agent Harness Development.app'
open -na 'dist/Agent Harness Development.app' --args \
  --backend-python "$PWD/.venv/bin/python" --workspace "$PWD" --demo
```

The native smoke check exercised the app's new-conversation command, a scripted
chat reply, removal of the launch token from the page URL, and service cleanup
after quitting. It used an isolated workspace and local state directory without
calling a model API. Build with `--debug` and set `HARNESS_DESKTOP_SMOKE_DIR` to
a writable directory when running the app executable in demo mode to reproduce
the check and capture a screenshot.

The expanded desktop candidate contained an arm64 launcher, the bundled
Python and llama.cpp runtime, and the final desktop stylesheet. The debug
launcher repeated the native smoke check with only the packaged runtime and
an isolated home directory. The explicit browser entry point also passed
its help check from the expanded package.

The previous browser-only candidate was 325,505,818 bytes. On macOS 27.2.1,
the expanded package payload ran with the bundled interpreter and native
libraries under an isolated home directory and a system-only PATH. Chrome
covered browser credential setup, scripted chat, document upload, and native
MLX, Chroma and BGE retrieval using verified cached weights. After the runtime
was moved to a fresh location, the packaged launch command recovered the same
conversation, hybrid revision and citation from the original home directory.
The follow-up built a temporary `0.1.1` package from the same source with new
version metadata. The `0.1.0` and `0.1.1` payloads both opened the same
isolated user state in Chrome. The hashes of the credential, document,
and session files were identical before and after the switch. This checks
packaged version changes and preservation of user state. A macOS Installer
transaction against a temporary APFS volume stopped at the administrator
requirement. The volume was detached. System installation, Installer-driven
upgrade, signing and notarization remain pending.

### Source distribution and wheel

Build both artifacts and install the wheel into an independent environment:

```bash
uv build
release_dir="$(mktemp -d)"
uv export --locked --no-dev --no-emit-project --no-hashes --output-file "$release_dir/requirements.txt"
uv venv "$release_dir/venv" --python 3.13
uv pip install --python "$release_dir/venv/bin/python" -r "$release_dir/requirements.txt" dist/agent_harness-0.1.0-py3-none-any.whl
uv pip check --python "$release_dir/venv/bin/python"
(
  cd "$release_dir"
  unset PYTHONPATH
  "$release_dir/venv/bin/agent-harness" --help
  "$release_dir/venv/bin/agent-harness" run --help
  "$release_dir/venv/bin/agent-harness" chat --help
  "$release_dir/venv/bin/python" -m agent_harness.cli --help
)
```

`MANIFEST.in` includes the environment template, uv.lock, Python demonstration files, and Markdown documentation in the source distribution. This is necessary because the release tests load examples/prepare_demo.py. The source archive also contains the runtime and tests. Local `.env` credentials and `.codex` configuration are excluded. The wheel contains runtime modules and command metadata; demonstrations and tests remain source-distribution/repository material.

When changing packaging, inspect the source archive, extract it, build a wheel from that archive, and run its tests against the installed wheel. Running only the checkout's tests can hide missing source-distribution files. Build artifacts are ignored by Git. Local package creation does not publish to a registry or create a release tag.

## Demonstration Inputs

Create disposable workspaces from the repository or extracted source archive:

```bash
demo_root="$(mktemp -d)"
uv run --locked python examples/prepare_demo.py repository --output "$demo_root/repository"
uv run --locked python examples/prepare_demo.py data --output "$demo_root/data"
```

The generator prints the resolved path and creates only fixed input files. It refuses existing output files/directories with exit code 2 and reports filesystem errors with exit code 1. Repeating a demonstration requires a fresh output directory; the generator never resets an existing workspace. It requires no credentials and makes no provider calls.

## Repository Editing Demonstration

The input workspace contains service.py with REQUEST_TIMEOUT_SECONDS=5 and a README documenting five seconds. Retries are zero.

The following command makes real model requests and requires learner execution:

```bash
uv run --locked agent-harness run \
  "Inspect service.py and README.md. Change the timeout from 5 to 10 seconds in both files. Keep retries at zero and preserve unrelated content. Modify only these two files. Read both files again and report verification results." \
  --workspace "$demo_root/repository" \
  --trace-file "$demo_root/repository-trace.jsonl" \
  --tools read edit
```

Default ask mode displays each validated action and requires terminal confirmation. Successful completion must leave the timeout constant at 10, the README containing `Request timeout: 10 seconds.`, and retries at zero. Compare the actual files to the initial fixture and confirm that unrelated content is unchanged. A final assistant claim alone is insufficient evidence.

## CSV Analysis Demonstration

The input is orders.csv with six rows, including a cancelled order and a paid row with an invalid amount. Only rows whose status is exactly `paid` and whose amount_cents is a nonnegative integer are included. Other rows are counted as excluded; sums use integer cents.

This command also makes real model requests and requires learner execution:

```bash
uv run --locked agent-harness run \
  "Read orders.csv and create report.json. Include only rows whose status is exactly paid and amount_cents is a nonnegative integer. Count all other rows as excluded. Output paid_orders, excluded_rows, total_amount_cents, and by_region. Calculate in integer cents using only the Python standard library. Preserve orders.csv and unrelated files. Read report.json after writing and verify its contents." \
  --workspace "$demo_root/data" \
  --trace-file "$demo_root/data-trace.jsonl" \
  --tools read bash
```

The original CSV must remain byte-identical. The only new workspace file is report.json with the following values; JSON key order is irrelevant:

```json
{
  "paid_orders": 4,
  "excluded_rows": 2,
  "total_amount_cents": 2500,
  "by_region": {
    "east": 1500,
    "west": 1000
  }
}
```

Bash can execute arbitrary local commands; selecting a workspace does not provide isolation. Review its displayed command before approval. Noninteractive ask refuses tool execution; use allow only for deliberately authorized unattended tasks. The generator does not supply a finished report.

## Offline Verification and CI

```bash
uv run --locked --extra ui --extra rag python -m unittest discover -s tests -v
```

The release-specific tests cover deterministic fixtures, non-overwrite behavior, CLI exits, command metadata, help without client creation, and both tool workflows. Scripted fake model responses drive the real CLI, dispatcher, permission policy in explicit allow mode, tools, and JSONL traces. Repository edits are read back; CSV aggregation runs through a real Bash subprocess using Python's standard library. These checks establish deterministic execution behavior, not a real model's ability to plan or solve the task.

`.github/workflows/ci.yml` runs on pull requests, main pushes, and manual dispatch. It installs uv 0.11.21, installs Python from .python-version, uses the lock file, runs offline tests, generates both inputs, builds distributions, and checks an isolated wheel installation outside the checkout. It has read-only repository permissions and no provider credentials. Dependency installation may access package repositories; offline tests make no provider requests.

At the P8 checkpoint on 2026-10-26, all 457 checkout tests passed without skips. A fresh source archive contained the required fixtures, tests, documentation, lock file, and environment template. A wheel rebuilt from that archive installed with the locked runtime dependencies into a new non-editable environment; all 457 tests from the extracted archive passed against that installation. Four outside-checkout CLI/module help commands, both source-archive fixture generation commands, and dependency consistency checks passed. No real model API was called. Remote GitHub Actions execution and live provider demonstrations were not performed in that acceptance run; no package was published and no Git commit or release tag was created.

P9a packaging regression on the same date passes all 495 tests in both the checkout and the extracted-source/installed-wheel setup. Async modules and their shared provider classifier are present in both distributions; async imports, the four CLI/module help commands, and dependency consistency checks pass. The CLI remains synchronous. See [Async Runtime](async-runtime.md) for the new Python API and its ownership tests. No real provider API, remote CI, or Git commit was involved in this check.

P9b packaging regression passed all 551 tests in both setups, including 56 streaming checks. The three streaming modules were present in the source archive and wheel; streaming imports, four command-help checks, and installed dependency consistency passed. At that checkpoint streaming was an opt-in Python API feature without a CLI flag; P10c subsequently exposed it in the CLI. See [Streamed Responses](streaming.md). No real provider API or remote CI was used. P9b was subsequently committed as 705c928.

### Enterprise workflow and P12 delivery preflight

The current source archive contains the GDUT service catalog and offline
fixtures. Tests resolve those resources relative to their own files so the
suite can run from an unrelated working directory. A wheel rebuilt from the
extracted source archive was installed into an isolated environment using
the locked UI and RAG dependencies. All 905 offline tests passed against the
installed wheel from outside the checkout. Dependency checks, CLI and Web
help, both demonstration input generators, and the archive inventory checks
also passed. The inventory includes the local concurrent controller, browser
assets and RSI source, and excludes local credentials, project-only Codex
configuration, and the local knowledge directory. Remote CI and publication
remain separate delivery steps.
