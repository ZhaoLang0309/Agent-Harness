# Development Showcase Dashboard

The dashboard is a read-only presentation of the Agent Harness: architecture,
module decisions, configuration descriptions, preset walkthroughs and recorded
evaluation evidence. It is separate from the user-facing Agent UI. It never
loads models, queries a vector database, runs tools, executes evaluations, edits
parameters or discovers private workspace files.

## Start

```bash
uv sync --locked --extra ui
uv run --locked --extra ui agent-harness-dashboard
```

Open the loopback launch URL, including its access token. The default port is
8766; `--port` selects another loopback port. The Python entry point is
`python -m agent_harness.web.dashboard`. No model key, weights, knowledge corpus,
database, Node build or external web service is needed. Stop with Ctrl+C.

## Pages

- **Overview:** selected Git baseline, delivered modules, clearly separated
  any explicitly pending development previews, test records and the current execution structure.
- **Architecture:** business/data/control explanations over preset task paths;
  clickable stages lead to their owning module. Planned capabilities are outside
  the current execution path.
- **Modules:** responsibilities, components, declared parameters and scope,
  design decisions, limitations and relative implementation paths with copy
  controls. Filter by implemented/development/planned.
- **Walkthroughs:** approved read, denied edit and local RAG scenarios, with
  step/back/reset and optional playback. All interactions modify browser state
  only. The RAG scenario explicitly separates recorded P02 rank changes from
  illustrative ingestion, model answering and persistence.
- **Evaluation:** recorded retrieval metrics, within-pipeline RRF/rerank
  comparison, P02, dataset denominators, resource observations and interpretation
  limits. No retired model/architecture history is included.
- **Roadmap:** only confirmed unimplemented capabilities, without fake APIs,
  components or measured results.

Runtime completion and application validation remain distinct in the explanations.
Saved conversation history is not described as cross-session memory. Async I/O
is not described as enterprise concurrency or child-agent delegation.

## Git and Delivery Status

The packaged snapshot presents implementation commit
`41d43fde5638afcc9f5e12bdea7d27f9d382920f`. Fifteen modules are implemented,
including preferences and experience, routing and handling plans, continuing
workflows, authorized business operations, and concurrent read-only runs.
Bounded delegation and general evaluation remain planned. The snapshot
commit updates the presentation while the displayed revision identifies the
implementation it presents.

`web/static/dashboard.json` is the reviewed presentation catalog and packaged
example snapshot. A module declares readiness, implementation paths and concise
explanations. The explicit exporter resolves a Git commit and checks the required
paths in its immutable tree:

```bash
uv run --locked --extra ui python examples/export_dashboard.py --revision HEAD --output .local-knowledge/dashboard-next.json
uv run --locked --extra ui agent-harness-dashboard --snapshot .local-knowledge/dashboard-next.json
```

The exporter runs only read-only Git commands. Declared-ready modules whose
required paths are not committed stay in development; planned modules remain
planned. Presence of files is not an automatic assessment of code quality:
readiness is a reviewed developer declaration made after implementation/testing.
The export never upgrades test or evaluation evidence merely because code exists.
It refuses an existing output filename. Exporting after a commit avoids trying
to embed a commit's own hash in its tracked source. Restart the server to select
a different snapshot; page refresh does not run Git or scan the workspace.

Keep completed historical task records. The showcase delivery status concerns
what is included in the selected commit, not whether an earlier engineering
checkpoint was checked off. Remove replaced components from the catalog; there
is no inactive-module status or retired-component browser.

## Evidence and Maintenance

The displayed implementation has a separate record of 905 offline tests,
including the 2026-11-23 isolated wheel preflight. The historical MLX Qwen
retrieval charts retain their 2026-10-30 measurement date and earlier code
revision `c0c1325`. The default llama.cpp BGE preparation replay is presented
separately with its own scope and measured p95 of 1.072 seconds. Both retrieval
records use 68 questions, with 59 answerable cases.
Generated-answer quality is unmeasured. Labels are assistant-reviewed, post-hoc
and pending learner review. RSS/MLX memory are not added, and retrieval preparation
p95 is not presented as whole-Agent response latency.

Before delivering a change, update code, configuration descriptions, current
documentation and the catalog together; verify tests and browser behavior, then
make a scoped Git commit when authorized. Export the intended presentation version
after committing. Do not accumulate finished uncommitted slices or silently reuse
obsolete evidence. Explicit user instructions to defer Git still take precedence.
The repository's project-local `.codex/config.toml` stays outside commits.

## Implementation and Verification

`web/dashboard.py` serves a bounded explicit snapshot and whitelisted static
assets. `web/boundary.py` shares loopback, bearer-token, origin and security-header
handling with the existing Agent UI. No runtime controller/session/model factory
is created by the dashboard. Frontend rendering uses DOM text nodes rather than
interpreting catalog text as HTML. There is one authenticated GET data endpoint;
there are no mutation, arbitrary-file or execution endpoints.

Verification on 2026-11-02: 801 offline tests pass. Six dashboard checks cover
authentication, read-only routes, foreign hosts/origins, content security, module
references and commit-status export. Real Chrome checks cover navigation,
module filters, architecture explanations, keyboard/step/playback/reset controls,
evaluation, refresh and 320/768/1440px layouts. The browser observes local GET
requests only, with no page errors. Distribution checks ensure snapshot/assets
and the standalone entry point are included without local sources, weights or
credentials. The authorized Git delivery is complete; no model API was called.

The 2026-11-23 refresh verified the implementation paths against
`41d43fd`. Chrome checked the hosting and concurrent-read walkthroughs,
the historical and current retrieval evidence, resilient navigation,
responsive layouts, and local GET traffic only.
