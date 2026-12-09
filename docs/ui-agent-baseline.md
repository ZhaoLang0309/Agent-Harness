# Basic UI Agent: Phase 1 Scope Review

Updated: 2026-10-29. The learner selected a local service plus browser UI and
delegated its design/implementation to the AI Agent. UI1-UI3 are implemented;
UI4 retains learner experience review. No real model API or Git commit was made.
The opt-in R1 local knowledge mode is now implemented; other enterprise
enhancements remain deferred. See [RAG operation and verification](rag-local-baseline.md). The client comparison below
records alternatives rather than an outstanding technology selection.

## Objective and Delivery Boundary

Let one user complete a bounded task through a usable interface: ask, observe
model/tool activity, approve or reject an operation, stop execution and inspect
the outcome. This is a general-purpose Agent over the existing runtime, not only
a chat window and not yet the complete enterprise Harness.

Reuse existing model/tool execution, permission callbacks, streaming/events,
input estimates/compaction, cancellation and completed-session mechanisms where
their semantics fit. CLI stdin prompts/signals are adapter-specific; replacing
them with UI interaction requires design and tests. Existing conversation history
does not provide durable unfinished-task recovery or cross-session memory.

The implemented baseline is single-user. The macOS desktop app uses AppKit and
WebKit to assemble a desktop window and a browser-independent launch experience.
The app starts and owns a private loopback Python service on an operating-system
assigned port. Both clients share the Starlette/Uvicorn application, bundled
HTML/CSS/JavaScript, session store, knowledge library, and model and tool runtime.
The desktop shell adds a workspace folder picker, keyboard shortcuts, native
dialogs, and a layout that follows the system light or dark appearance. A hosted
website would execute tools on its server, not automatically on the visitor's computer.

## Implemented Minimum Behavior

| Capability | Included baseline | Observable acceptance |
| --- | --- | --- |
| Ask and inspect | Task input, response, working/waiting/terminal state; provisional output clearly distinguished if streamed | The user sees a final result or honest termination; provisional text is not misrepresented as a completed answer |
| Tool visibility | Show the requested operation, relevant arguments, bounded output and execution outcome | A read-only file task goes through the actual tool path; tool success and overall run completion are distinct |
| UI confirmation | Review and approve/deny a correlated pending operation without terminal input | Denial does not execute; duplicate or stale approval cannot authorize another call or revive a stopped run |
| Cancellation | Stop active execution and pending confirmation using existing cleanup semantics | Show stopping until owned work settles; then cancelled or a precise failure, with no fabricated rollback or automatic replay |
| Basic sessions | New/switch conversations and reopen saved completed history | Histories and run/approval ownership do not cross sessions; no claim that an interrupted task resumes after restart |
| Setup and workspace | One supported model adapter, documented credentials/setup, explicit execution workspace | Missing configuration is actionable; secrets stay in the trusted backend and out of browser bundles and user-visible traces; workspace location is clear |
| Failure handling | Show model/tool/configuration/connection errors without false success | The user can distinguish failure, denial, cancellation and completion; an unknown backend outcome is not silently treated as cancelled or retried |

Only one run is admitted across all conversations at a time; competing starts
return conflict instead of queuing or executing twice. Refresh can inspect the
same in-memory run. Closing/disconnecting the browser does not cancel it; a
disconnected client reports unknown outcome and does not replay a request.
Reopen the launch URL to inspect/stop it. Normal server shutdown requests
cancellation and waits for owned cleanup. Restart only restores completed history,
never automatically resumes incomplete work. Unsaved empty conversations may
disappear on restart. This is not a durable-job or capacity claim.

## Representative Acceptance Cases

1. Normal task: read a known file in a disposable workspace and report a fact
   traceable to its content. The UI shows the operation, permitted execution and
   result; no canned answer bypasses the runtime.
2. Denial: refuse a proposed file modification. The file remains unchanged and
   the model receives the actual denial according to runtime semantics.
3. Cancellation: stop during model/tool work or approval waiting. Cleanup and
   pending confirmations settle correctly; late feedback cannot start new work.
4. Isolation/history: start another conversation and switch back; completed
   histories remain associated with the right conversation, including after the
   documented save/reopen path.
5. Failure/setup: missing credentials, provider failure and client disconnection
   produce explicit status rather than endless progress or automatic duplicate
   execution. Browser disconnect preserves the backend run; server restart does
   not restore unfinished execution.

Offline scripted models can verify orchestration and tool behavior. Client
interaction must also be checked in the actual selected UI. Real-model task
quality is separate and requires explicit authorization; P13 remains paused.
Do not claim new runtime test results for this requirements document.

## Client and Execution Placement Comparison

| Form | Experience and engineering implications |
| --- | --- |
| Browser UI + local Python backend | Keeps the existing Python runtime on the user's machine and uses a browser for interaction. No desktop shell is required, but the user must start/install the local backend. Local endpoints and workspace access still need deliberate boundaries. |
| Hosted browser UI + remote backend | A URL makes remote demonstrations convenient, but tools access the server environment. Accessing a visitor's local workspace needs a separate transfer/bridge design. Authentication, user isolation and hosted execution expand scope. |
| Desktop application + local Python runtime | Fits local workspaces and application-managed startup, but adds application packaging, runtime bundling/process lifecycle and platform-specific release work. A desktop shell does not itself provide safe tool execution. |

These are architecture estimates, not measured performance or build compatibility.
Browser filesystem access requires supported APIs and user permission; do not
assume an arbitrary local path supplied to a remote website grants server access.
[MDN File System API](https://developer.mozilla.org/en-US/docs/Web/API/File_System_API)

As one illustration, Electron separates main/renderer processes and exposes native
desktop functionality through its main process. Other desktop technologies have
different packaging/resource characteristics; Electron is not selected here.
[Electron process model](https://www.electronjs.org/docs/latest/tutorial/process-model)

## Explicitly Deferred

RAG and framework selection; advanced context strategies beyond current controls;
cross-session semantic memory; durable tasks, autonomous continuation and workflow
engines; enterprise identity/multi-tenancy; hosted high concurrency; plugin
marketplaces; multi-client delivery; broad model-provider support; automatic
desktop updates and a full file-management interface. Existing MCP capabilities
remain reusable but need not all receive first-release configuration screens.
A local working directory is not a sandbox; available tool scope must be clear.

## Review and Increment Order

UI1 selected minimum scope and local browser form. UI2 implements the visible
question/tool/result path. UI3 adds interactive control and basic sessions.
UI4 records technical checks and retains learner review of the whole experience.
Each implementation task gets its exact files/helpers, dependencies and checks
in chat just before assignment. Do not finish every API/storage/UI design before
building the first complete path. UI details may be refined without restarting
enterprise requirements analysis.

After UI acceptance, select one concrete Phase 2 need and complete its engineering
loop. Retain the enterprise three-layer target and prior accepted E1/E2/E1a/E2a
records, but they do not require all target modules in the UI baseline.

## Start and Configure

```bash
agent-harness-ui
```

From a checkout, install the UI dependencies with `uv sync --locked --extra ui`
and use `.venv/bin/agent-harness-ui` if the environment is inactive.

Open the printed URL including its access-token fragment. The browser stores that
token in sessionStorage and removes it from the address bar. A new server process
generates a new token, so reopen its new launch URL after restart. API requests
require the token and reject foreign origins/hosts; there is no remote-bind option.
These controls are for a local single-user application, not enterprise identity.

### Connect the default model

From an empty environment and state directory, the launch URL opens a
**Connect DeepSeek** form. Enter the API key and select **Save and start
chatting**. The default model is `deepseek-flash`. Opening the UI and saving
are local operations. Save checks local input and storage, and the first
message makes the first provider request.

The backend uses `DEEPSEEK_API_KEY` from the environment first, then from the
workspace `.env`, then the browser-saved key in the selected state directory.
`DEEPSEEK_MODEL` remains a developer override. An existing credential skips
setup. Use **Model setup** to replace a browser-saved key. For credentials
supplied by the environment or `.env`, update the original source and restart.

The browser-saved key is an unencrypted owner-only file at
`<data-dir>/credentials/deepseek` (mode `0600`), shared by launches using that
state directory. Browser setup leaves the workspace `.env` alone. The loopback
API reports only whether a key is configured, whether it can be managed in the
browser, and the active model name. A failed save leaves the prior configuration
intact. API requests for chat before setup return an actionable error.

First-start verification covers a clean setup and first streamed reply,
restart with the browser-saved key and conversation, and direct entry with an
existing `.env`. The Chrome fixture substitutes an offline provider and verifies
zero model clients before a message is sent. Offline HTTP checks also cover
environment precedence, authorization, input validation, and a failed local
save. The full 907-test offline suite passed.

### Import a local document

Start the usual UI and open **Knowledge base**. Select a single UTF-8
`.txt` or `.md` file up to 256 KiB, then choose **Import document**.
The background job reports processing, ready, or a retryable failure while
chat remains available. **Replace document** asks for confirmation and
retains the active revision until the replacement is ready.

The standard UI installation includes BM25. On Apple Silicon the launcher
uses hybrid search when the embedding and BGE reranker artifacts, supported
runtime packages, and `llama-server` are already available. The panel shows
the selected backend and offers setup when the runtime is installed. The
explicit `--knowledge` launcher still uses its configured manifest and
publication workflow.

The launcher stores the last successfully published text in the workspace's
state directory. On restart it restores the document and prepares its index.
The conversation and embedded historical excerpts remain readable when the
active document is replaced. Citations show filename and line range and
expand to the exact saved lines. Import and indexing use local processing.
In live mode, a later question can send relevant passages to the configured
answer model.

Offline verification covered 910 tests. Chrome with a scripted provider
verified import, a grounded reply with exact original lines, an invalid
replacement followed by a successful retry, an unsupported question, and
restart with both the published document and the historical citation.
The hybrid integration check uses a test encoder and reranker with local Chroma.

### Prepare hybrid retrieval in the browser

Open **Knowledge base** and choose **Enable hybrid search**. If files are missing,
confirm the displayed ModelScope download size. The default MLX embedding and
BGE reranker weights use about 1.59 GB together. The setup panel reports local
runtime requirements, downloaded bytes, model startup, and indexing. The
launcher and panel do not start downloads on their own.

Setup requires Apple Silicon macOS, `llama-server`, and the optional `rag` and
`rag-mlx` dependencies. Resolve any listed requirements and restart the launcher.
Keyword search and chat remain available during setup. A replacement document
can be imported after setup finishes. The active document gets a fresh revision
after the hybrid index can be queried. If no document exists, setup checks a
local test passage and the first import uses the prepared models.

Cancel setup or retry a failure using the same panel. The application retains
validated model files in `<data-dir>/models/mlx` and discards unfinished transfers.
If integrity checking finds another file needs downloading, the page requests
confirmation for the revised size. Restart restores the last active backend and
document. A cancelled or failed switch leaves the previous published document
and retrieval mode available.

Native acceptance on 2026-12-09 used a SHA-256-verified temporary
`llama-server` b10976 on Apple Silicon. Chrome activated the hybrid backend
after fetching one pinned 715-byte configuration file from ModelScope and
verifying the remaining cached model files. The real MLX encoder, Chroma, and
llama.cpp BGE reranker produced a cited result with a scripted answer model.
Restart recovered the same revision and citation without a new setup job.
The launch without `llama-server` also reported its missing dependency while
allowing keyword indexing. No external inference service was used.

### Offline demo and local state

Use `agent-harness-ui --demo` to launch the scripted demo.
The explicitly labeled demo recognizes `read PATH` and `wait` (a cancellable
30-second wait). It invokes the actual read tool after confirmation but uses no
model service.

Use `--port` to change the loopback port and `--data-dir` for a writable state
root. Default state is `~/.local/state/agent-harness/ui`, partitioned by the
resolved workspace path. Completed histories use atomic session writes; a failed
save preserves prior accepted history and displays a failure. State is unencrypted
local data; do not treat this as a tenant store. At most 100 conversations are
loaded/created per workspace per process; malformed/incompatible saved sessions
are skipped and counted in `/api/state` without deleting them. There is no history
deletion UI yet. CLI and UI session schemas are shared; their storage locations
and application interaction are separate.

The toolbar's **Saved preferences** entry manages the procedural answer format.
An explicit chat request produces a proposal requiring Save confirmation.
Accepted preferences apply to subsequent runs across conversations, and settings
can replace or delete them. Preferences and per-run revision diagnostics use a
local SQLite database with server-owned user/workspace scope. See
[User Preference Memory](user-preference-memory.md) for precedence and acceptance.

**Work experience** manages the fixed edit-conflict recovery source. Extraction
uses the configured model in live mode and a scripted extractor in demo mode.
Verified recipes can be selected for relevant editing runs and can be stopped,
revalidated, or deleted. Mechanism status and actual benefit are shown separately.
See [RSI experience](rsi-experience.md).

Default runs retain at most 20 history turns and use an estimated 16,000-token
input cap with oldest-completed-turn compaction, plus existing 10-model-step and
20-tool-attempt limits. These are estimates/request limits, not exact cost or
durable task budgets. Only 200 recent lifecycle events and 24,000 characters of
provisional text are retained for presentation. The UI renders user/tool content as text. Assistant Markdown is tokenized by
vendored Marked and rendered through an explicit DOM-node allowlist, never by
inserting model-provided HTML. Raw HTML stays literal, unsafe link schemes are
not clickable, and remote images are represented by text without fetching them. Tool arguments/results are visible locally and
approved tools can access sensitive workspace data; the Bash tool is not a sandbox.
Inherited POSIX runtime limitations still apply; native Windows is not verified.

Model resources are created lazily per run and closed by their factory. The server
does not retain a model invocation while idle. Terminal prompts are not reused:
the runtime-owned permission worker waits for an application-loop decision,
correlated by run and unique approval IDs. Cancelling invalidates the pending
decision and waits for runtime cleanup. No runtime core module was rewritten.

## Verification Checkpoint

On 2026-10-29, 658 offline tests passed with no skips, including 18 new controller
and HTTP tests. Coverage includes actual denied file edits, stale confirmations,
single-run admission, cancellation cleanup, workspace history separation,
save-before-replace failure, provisional-stream failure without replay, strict
request fields/body limits and origin/host/token boundaries. A deliberate removal
of approval-ID validation made its regression test fail; the guard was restored.

An actual local Chrome run exercised the demo read tool, approval/denial,
cancellation, refresh, conversation switching and 320/768/1280px layouts without
page errors or horizontal overflow. The optional `tests/browser_ui.cjs` script
accepts the offline server launch log and an optional screenshot path; it requires
Playwright/Chrome supplied separately, not a product runtime dependency. Never run
it against a live provider. Source/wheel data includes the HTML, styles, application
and message-renderer scripts, vendored Markdown lexer and its license.
The final source archive was rebuilt into a wheel, installed with the UI extra
in an independent non-editable environment, and all 658 tests passed again from
the extracted source outside the checkout. Installed command help, bundled assets
and dependency consistency checks passed. Concurrent server instances must not
share the same workspace/state root; cross-process coordination is not provided.
No real model API or remote CI was run. UI4 remains open for learner experience.


## Message Presentation Update

The screen prioritizes reading a conversation over displaying runtime payloads.
User messages are compact right-aligned bubbles; assistant responses use a bounded
reading width and normal prose. Headings, emphasis, lists, quotes, simple tables,
links, inline code and fenced code are supported. Code blocks show a language
label and a copy control; copying a response preserves its original Markdown.
Arbitrary HTML, automatic image loading, previews and executable code are excluded.

Calls and matching tool observations form one collapsed card showing operation,
target and explicit completed/denied/failed/unavailable-result status. Expanding
the card reveals arguments and observation. Open cards stay open across polling.
The running prompt appears in the conversation; provisional text is labeled.
Completed history replaces the provisional turn instead of duplicating it in a
second result panel. Run details remain collapsed diagnostics, not main content.

The composer remains visible, Enter sends and Shift+Enter adds a line; composition
events do not submit unfinished IME input. Output follows the bottom while the
reader stays there. Scrolling up suspends following and exposes a latest-message
button. Keyboard focus, reduced motion and 320/768/1280px layouts are supported.
The dedicated offline `tests/browser_messages.cjs` checks formatting, copy,
untrusted HTML/link/image behavior, paired tools, polling, streaming transitions,
scroll preservation/following and responsive layout using presentation fixtures;
the separate smoke script still exercises actual offline tool execution.

Reference rationale (reviewed 2026-10-29): use readable prose/code separation
from [ChatGPT's documented blocks](https://help.openai.com/en/articles/20001246-working-with-writing-blocks-and-code-blocks-in-chatgpt),
visible tool operations and explicit permissions from
[Claude Code's documented transcript model](https://support.claude.com/en/articles/14553413-claude-code-cheatsheet),
and the separation of application layout concerns in
[DeepSeek Harness UI layout](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/client/ui-layout/README.md).
These are structural references, not copied branding or claims of pixel parity;
no signed-in reference-product screen was inspected.

Marked 17.0.5 is vendored under its MIT license, retained beside the asset as
`marked.LICENSE.txt`. Its [lexer](https://marked.js.org/using_pro#the-lexer)
supplies tokens; the application does not use Marked's generated HTML.
The checked-in UMD file SHA-256 is
`0db7abc826b5ac76f6ed11951ae34074ba50438ce6ea8d52889203779e5cbbad`.
It is served locally with the same CSP; no CDN or new Python dependency is needed.


The delegated UI4 acceptance passed on 2026-11-11. The offline browser ran the
documented local demo and exercised tool approval and denial, cancellation,
history after refresh, responsive layouts, safe Markdown and grouped tool
messages. A clean workspace without provider credentials received the expected
startup error. The offline source and wheel builds contained the UI assets,
and all 816 offline tests passed. The I2 retrieval review began after acceptance.
