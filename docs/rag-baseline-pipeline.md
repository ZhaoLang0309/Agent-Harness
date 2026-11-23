# Local RAG Pipeline

This is the agreed first complete local RAG baseline, not a component-tuning
program. The enterprise Harness keeps its existing runtime and browser UI;
this knowledge adapter supplies grounded answers without workspace tools.

## Default Combination

| Stage | Baseline |
| --- | --- |
| Sources/chunking | Existing four GDUT pages and 33 reviewed structural evidence units; no source or chunk changes |
| Embedding | ModelScope `mlx-community/bge-m3-mlx-fp16`, revision `5b7895478b105b3cfd802d9d97bdbf8ede329742`; dense CLS pooling, normalized 1024-dimensional vectors |
| Vector storage | Embedded Chroma `PersistentClient`, cosine distance, explicit embeddings; no database server or automatic embedding downloads |
| Candidate retrieval | Existing BM25S/jieba plus Chroma dense search, 16 candidates per route, deduplicated equal-weight RRF with constant 60 |
| Reranking | BGE reranker v2 M3 Q4_K_M GGUF via managed local llama.cpp; stable fused-order ties |
| Context | Select reranked top-8, reuse whole-unit packer with 4000 estimated reference tokens; final request keeps the existing 16000-token estimate limit |
| Answer | Existing configured answer provider, Agent-directed lookup, caller-selected evidence rules and admitted-ID checks |
| Experience | Existing UI conversation, source text/location/link, cancellation, completed-history persistence and visible failures |

The preparation command fetches the pinned embedding and GPUStack reranker
files from ModelScope, checks size and SHA-256, and publishes each verified file
atomically. The reranker is pinned to ModelScope commit
`d49f7d400a3f5fa38ebd1ffe116b2ef15ffefbc2` and matches the evaluated GGUF
byte for byte. Inference uses local files. BGE-M3 dense uses normalized CLS
embeddings. The Agent can formulate a standalone query from the current question.

## Start on Apple Silicon

Install the optional dependencies, prepare the sources if not already present,
then download the selected models. Package/model downloads need network access;
model inference is local.

```bash
brew install llama.cpp
uv sync --locked --extra ui --extra rag --extra rag-mlx
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_gdut.py --output .local-knowledge/gdut
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_mlx.py
uv run --locked --extra ui --extra rag --extra rag-mlx agent-harness-ui --demo --knowledge .local-knowledge/gdut/manifest.json --rag-models .local-knowledge/models/mlx --index-dir .local-knowledge/chroma
```

Source preparation refuses to overwrite an existing source directory; skip that
step when the accepted snapshot is already present. Open the authenticated
loopback URL printed at startup. `--demo` uses real local retrieval/reranking but
a scripted answer preview, clearly labeled as such. It makes no answer-model API
call. Knowledge questions produce a source preview and an explicit information
gap. In Auto mode, `hello` demonstrates a response without retrieval.
To use the configured live answer provider, omit `--demo`; doing so makes model
API requests when the user submits a question. No live answer call was made as
part of this delivery.

Plain `--knowledge` without `--rag-models` runs the portable lexical baseline.
The full pipeline requires Apple Silicon macOS. Chroma belongs
to the generic `rag` extra; platform-specific inference libraries belong to
`rag-mlx`. Normal Harness imports do not load a model or database.

Dependency license note: the installed `mlx-embeddings` 0.1.0 package declares
GNU GPLv3; its license is distinct from the model weights and MLX core. This
baseline does not describe the entire dependency set as permissively licensed.

The vector collection is keyed by corpus, evidence texts/IDs and encoder
identity. Restarting reuses existing document vectors; repeated imports do not
append duplicate evidence. Incomplete imports are rebuilt. Different model or
corpus content uses another collection, avoiding mixed vector spaces. This is
full-snapshot rebuild behavior. The owning composition context loads models
once and releases them after UI shutdown has joined the active run and any
publication. Chroma manages its embedded client lifetime.

## Knowledge Conversations

| Web mode | API value | Evidence required for an answered result |
| --- | --- | --- |
| Auto | `auto` | The Agent chooses. A turn that attempts lookup cannot fall back to an ungrounded general answer. |
| Require evidence | `required` | Current admitted evidence and valid citations. A same-revision batch may be reused. |
| Search again | `fresh` | A search that admits evidence during this turn, plus valid citations. |

The request body of `POST /api/sessions/{session_id}/runs` accepts
`knowledge_mode` and defaults to `auto`. Use the explicit caller mode when the
evidence rule must be enforced. In Auto, recognizing a knowledge question from
its wording depends on the model.

The shared model/tool loop exposes only `knowledge_lookup` in this mode.
`search` takes a standalone question. `reuse` takes a standalone question and
selected evidence IDs from the latest admitted batch in that conversation.
The Agent decides relevance and may ask a clarifying question. The Harness
checks the published revision and index identity before reuse. The model sees
only eligible IDs and titles before activation. Prior assistant answers and
tool payloads remain in the saved conversation, while later knowledge requests
retain user wording and replace historical assistant text and tool observations
with protocol-compatible placeholders. Only the current admitted batch is
injected, as quoted reference data counted against the model input budget.

The final response has five fields.

- `basis` is `general` or `knowledge`.
- `status` is `answered`, `needs_clarification` or `insufficient_evidence`.
- `answer` is nonblank user-facing text.
- `citations` lists unique IDs from the current admitted evidence for an answered
  knowledge result. Inline `[E...]` markers must also appear in this list.
- `missing_information` lists specific gaps for clarification and insufficient
  evidence. It is empty for answered results.

Clarification is available in all three modes. An insufficient-evidence
response requires a completed lookup, which can return an empty evidence set.
Invalid output, unavailable retrieval and unresolved conflicts are distinct
turn failures. The UI buffers answer text and only saves validated answers.
Structural checks establish citation membership. Semantic relevance,
answer correctness and citation entailment still require separate evaluation.

The browser groups each completed question, answer, retrieval summary and
source snapshot under a stable turn ID. Citation buttons open and focus the
passage from that exact turn. Cards show the saved local excerpt and display the
source address as plain text. Source diagnostics are expandable below the
answer. Existing knowledge-conversation files without IDs receive deterministic
IDs on load, which are saved with the next recorded turn. The original
retrieval mode is unknown for those older turns. The local history retains the
latest 20 completed, failed or cancelled turns. Failed turns record the
question, mode, status and available validation category. Rejected drafts and
failed-turn messages are excluded from the model's subsequent context.

The live knowledge provider requests JSON output. The model receives the
current answer JSON schema and a complete example as request-only system
instructions. The saved system prompt remains compatible with existing sessions.
The final envelope still passes the local field, citation and mode checks.

Validation logs and saved failure records distinguish the following categories.

| Category | Meaning |
| --- | --- |
| `invalid_json` | Blank, malformed, fenced or otherwise unparsable JSON |
| `missing_fields` | A required answer field is absent |
| `invalid_field_values` | A field has an invalid type, value or combination, or an extra field is present |
| `invalid_citations` | Citations are missing, duplicated or outside the admitted evidence |
| `lookup_required` / `grounding_required` / `fresh_search_required` | The answer did not satisfy the turn's evidence rule |

Records include up to eight safe issues with a known field name and an error
code. When missing fields and invalid values coexist, the primary category is
`missing_fields` and the issue list records both. Unknown field names are
represented as `$`. Logs omit response bodies and invalid values. Historical
`invalid_output` records remain readable and retain their original category.
See [DeepSeek JSON output documentation](https://api-docs.deepseek.com/guides/json_mode/).

Open **Run details** below a knowledge turn to see model responses, model
attempts, tool calls, observed model and tool time, and provider-reported
input, output, and total tokens. The token sum covers responses that included
usage. The coverage row identifies partial or missing usage. Model time sums
observed responses and failures. Tool time sums matched start and finish events.
These durations omit unfinished work and are separate from end-to-end latency.
The session stores the summary with each completed or failed turn. For older
sessions, the latest completed turn can recover counts and usage from its
saved run. Historical stage times and attempt counts are unavailable.

## Publish a Local Revision

1. Stage updated source files beside the configured manifest, using new names.
   Preserve the old files and set the new file names and SHA-256 values in a
   replacement manifest. Atomically replace the manifest at the configured
   path once staging is complete.
2. In the toolbar, open **Knowledge base** and select **Publish local knowledge**, or use
   the existing authenticated API boundary to call `POST /api/knowledge/publish`.
   The command takes no path or input document from the caller.
3. Wait for publication to finish. The server validates the staged sources
   and prepares their matching retrieval index before switching the active
   snapshot. A failed publication leaves the running snapshot available.
   Startup reads the manifest on disk, so correct an invalid staged manifest
   before restarting.

The knowledge base identity is stable for a configured manifest path. Its
corpus fingerprint identifies the published content. Index configuration has
a separate identity. Previous turns retain their original source cards and
are marked historical when their revision differs. A stale reusable batch is
rejected before activation and can be replaced by a search in the same attempt.
A completed lookup, including an empty search, pins the current snapshot.
If publication changes it during the attempt, the Harness discards the attempt,
pairs pending tool calls with skipped feedback and allows at most one fresh
attempt from the original conversation with the remaining step and tool budgets.
A second conflict or insufficient remaining budget ends the turn. No draft
from a conflicted attempt is streamed or saved.

Publication and final answer commit are serialized on one local application
event loop. Existing readers can finish using their snapshot handle, and old
Chroma collections remain on disk. Reopening a conversation preserves its
history and still requires revalidation before reusing evidence. The conversation
format uses a new storage namespace. Files created by the pre-conversation RAG
preview remain on disk and are outside the new UI's session list.

## Evaluation and Acceptance

Reuse the frozen 68 queries, existing exact-string corpus and v1 relevance
sidecar. Do not change labels to accommodate a new model. Record candidate-union,
RRF top-8, reranked top-8 and admitted-context IDs separately. Reuse real Ragas
ID precision/recall, mandatory completeness, nDCG@8 and required MRR with the
[accepted denominator/empty/unjudged rules](rag-retrieval-evaluation.md).

```bash
# Real local models and database; no answer generation, network guarded.
.local-knowledge/mlx-env/bin/python tests/mlx_rag_integration.py
.local-knowledge/mlx-env/bin/python examples/evaluate_local_rag.py --output .local-knowledge/mlx-rag-observations.json
# Existing isolated Ragas environment; IDs only, no model loading.
.local-knowledge/ragas-env/bin/python examples/evaluate_local_rag.py --input .local-knowledge/mlx-rag-observations.json --output .local-knowledge/mlx-rag-scores.json
```

The `.local-knowledge/mlx-env` path above is an optional isolated installation of
the same `[ui,rag,rag-mlx]` extras; a normal `uv run` environment works as well.
Evaluation refuses existing output paths. Each corpus warms one complete query,
then records one measured request per case. p50/p95 are descriptive baseline
observations, not a concurrency or statistically independent benchmark. RSS and
MLX peak allocation are reported separately because unified-memory allocations
must not be added blindly. Startup/indexing are outside query timings.

Acceptance is one usable path: persisted import -> hybrid candidates -> reranking
-> budgeted evidence -> constrained/validated output -> readable UI and sources.
Tests cover persistence, duplicate import, index isolation, cancellation, invalid
scores, unknown references, failed output and restoration. Offline demos verify
orchestration; actual answer quality needs separately authorized live evidence
and representative manual review of correctness, support and insufficient-evidence
handling. Record weak cases for later needs rather than expanding this slice into
component optimization. P13 remains paused.

## Delivery Evidence

Executed on 2026-10-30, Apple M4 / 16 GB. ModelScope downloads passed every pinned
file hash. Runtime versions: MLX 0.32.4, mlx-lm 0.32.2, mlx-embeddings 0.1.0,
Chroma 1.5.9 and BM25S 0.2.14. Actual local inference ran with network connections
blocked. The ordinary desktop sandbox did not expose Metal; the explicitly
authorized local-model checks ran with GPU access instead.

All 68 unchanged questions were observed once after one warmup per corpus.
The 59 answerable questions supply the numeric metrics below; nine unsupported
or clarification questions remain N/A under the existing contract.

| Stage | ID precision | Relevant recall | Required complete | nDCG@8 | Required MRR@8 |
| --- | --- | --- | --- | --- | --- |
| Candidate union | 0.0974 | 1.0000 | 1.0000 | N/A | N/A |
| RRF top-8 | 0.1886 | 0.9308 | 0.9831 | 0.8771 | 0.8607 |
| Reranked top-8 | 0.1992 | 0.9661 | 1.0000 | 0.9151 | 0.9138 |
| Admitted context | 0.1992 | 0.9661 | 1.0000 | 0.9151 | 0.9138 |

P02's two mandatory clauses move from RRF ranks 9/17 to reranked ranks 7/4,
both admitted. EX10's correct identifier passage moves from rank 2 to rank 1.
These observed improvements do not establish a general guarantee for negation,
all exact identifiers or arbitrary enterprise documents. The v1 relevance
judgments remain post-hoc assistant labels pending learner review. No label,
chunk, query or reference budget was changed to obtain these scores.

Measured preparation p50 is 1.322 s and p95 is 2.819 s, including retrieval,
reranking and packing. This exceeds the earlier proposed 2-second whole-chain
target, which is not claimed as passed. It is recorded as the selected baseline's
cost; no additional optimization sweep was started. Process peak RSS is
2,684,289,024 bytes (2.50 GiB), and MLX peak allocation is 2,233,706,156 bytes
(2.08 GiB); these overlapping unified-memory measurements are not summed.
The RSS observation includes model/index initialization and both models resident;
it is not a concurrency or total OS memory claim.

The local MLX smoke check verifies finite normalized 1024-dimensional embeddings,
single/batch padding consistency, nonconstant relevant/irrelevant scores and
last-position/full-forward score agreement. All 795 offline tests pass, including
real Chroma persistence checks and structured UI validation/restoration. The same
795 tests pass outside the checkout against a wheel rebuilt from the source
archive. Real Chrome checks pass for source rendering, refresh, insufficient
evidence, session isolation, cancellation and 320/768/1280px layouts with no page
errors. The offline UI
uses actual local retrieval/reranking and the explicitly scripted answer preview.
Answer-model correctness/faithfulness have not been measured.

Detailed observations/scores remain Git ignored at
`.local-knowledge/mlx-rag-observations.json` and `mlx-rag-scores.json`. Historical
R2b/R2c reports, frozen labels, completed task records and `.codex/config.toml`
remain unchanged. These original measurements made no external model API call
or Git commit. Git delivery subsequently completed on 2026-11-02 in
`c0c1325`; the synchronized Dashboard now presents RAG as implemented. The
version association was checked against the five recorded runtime file hashes,
without rerunning or redating the experiment.


## Knowledge Conversation Verification

Verified on 2026-11-10. All 808 offline tests passed. The scripted-model
acceptance suite covers mode enforcement, same-conversation reuse, stale
evidence, conflict recovery and limits, cancellation, invalid output and
an authenticated publish/search flow against real embedded Chroma. The
publication check verifies separate collections and retention of the old
readable snapshot after a failed publication. Chrome passed the offline
knowledge flow in both BM25 and actual local MLX/Chroma configurations,
including mode selection, source cards, publication, refresh, cancellation
and mobile widths. The answer model was scripted in both configurations.


## I2 Review After UI4

On 2026-11-11, the frozen 68-query suite ran on the pinned local MLX models
against a fresh Chroma index. The four ordered evidence-ID stages matched
the previous baseline for all 68 queries. All 59 answerable queries retained
their complete required evidence. Admitted-context relevant recall was 0.9661
and nDCG@8 was 0.9151 under the existing labels.

| Warm preparation stage | p50 | p95 |
| --- | ---: | ---: |
| Candidate retrieval and fusion | 0.079 s | 0.482 s |
| Reranking | 1.281 s | 2.684 s |
| Full evidence preparation | 1.414 s | 2.800 s |

Reranking accounted for 91.0% of summed preparation time across the 68 cases.
Full preparation remains above the proposed 2-second p95 target. The next
performance slice is to reduce reranking time and compare ordered evidence
and resource use against this baseline. Process peak RSS was 2.24 GiB and
peak MLX allocation was 2.59 GiB, reported separately. These timings exclude
startup, indexing and answer generation.

The user-run teacher mobile VPN answer was reviewed against its two saved
citations. The installation, server configuration, CAS and verification steps
were supported by the mobile guide. The troubleshooting instructions were
supported by the FAQ. This is one answer-quality check. The frozen replay
measures evidence retrieval, and the test run did not call an external model.

The first performance experiment grouped reranking candidates by token length,
with up to four candidates and 2,048 padded tokens per batch. The local MLX
smoke check passed. Across the 68 frozen questions, the candidate and fusion
orders matched the baseline. Reranked evidence order changed for 33 questions.
Required evidence remained complete for 59/59 answerable questions and relevant
recall remained 0.9661. Admitted-context nDCG@8 fell from 0.9151 to 0.9125.
Preparation p50 was 1.355 s and p95 was 7.996 s. Retrieval p95 also rose from
0.482 s to 2.851 s in this run, so the comparison does not isolate the cause
of the latency change. The candidate was reverted and the single-pair
reranker remains the baseline. Both reports were produced locally without
an external model API.

The paired replay on 2026-11-11 shared one model and index per corpus and
alternated the variant order. The short gate ran four pairs per question for
B2, EN10, MX02 and EX10. No pair reached the stop thresholds of one second
in candidate retrieval or ten seconds in full preparation. MX02 changed
the admitted evidence set in all four pairs. EN10 preserved the order in
all four pairs.

The full replay ran one pair per question. Preparation p50 moved from 1.251 s
to 1.155 s and p95 from 2.485 s to 2.147 s. The batched variant was faster
on 57 of 68 questions. Candidate retrieval p95 was 0.269 s and 0.224 s,
respectively. The previous continuous slowdown did not recur. Batched
reranking changed the evidence order for 33 questions and the admitted
set for eight. Both variants retained complete required evidence on all
59 answerable questions. Admitted-context nDCG@8 was 0.9151 and 0.9125,
respectively. The batched variant remains experimental because preparation
p95 exceeded the proposed 2-second target and ranking quality declined.
The replay used local models with network blocked.

A six-pair recheck alternated execution order for B2 and MX04. B2 moved the
same required passage from rank one to rank two in all six pairs, with the
admitted set unchanged. Preparation median fell from 1.125 s to 0.966 s.
MX04 retained the same first passage but changed the admitted set in all six
pairs. Its preparation median fell from 1.573 s to 1.509 s. The slowest
batched MX04 run was 1.677 s, compared with the earlier 3.890 s observation.
The recheck confirms the ranking changes and does not reproduce that latency
spike. It does not establish a new full-suite p95.

## Maintained Local Reranker Comparison

On 2026-11-11, Homebrew llama.cpp 0.9.0 (build 12110, commit cd959bae9)
served the ggml-org Qwen3-Reranker-0.6B Q8_0 GGUF on loopback. The model
revision was `a02f48bb4f057028298c21fa033da2b30d7742d5` and its verified
SHA-256 was `22c9979ce4fbcdc5acdc310c6641c32797eff1aa980b8f7a2db8a8ea23429a48`.
The comparison reused frozen candidate IDs and their order, then used the
same top-eight and evidence budget. It evaluated the runtime and quantization
together. Each backend ran separately. Timing includes reranking, packing
and local HTTP overhead for llama.cpp. Retrieval and startup were excluded.

Four repeats of B2 and MX04 produced a stable order within each backend.
Both preserved the top passage. The B2 medians were 1.094 s for MLX and
1.147 s for llama.cpp. The MX04 medians were 1.512 s and 1.599 s. Short-run
sampled peak process RSS was 686 MiB and 1,652 MiB, respectively.

| Fixed-candidate 68-query replay | MLX | llama.cpp |
| --- | ---: | ---: |
| Rerank and pack p50 | 1.201 s | 1.313 s |
| Rerank and pack p95 | 1.666 s | 1.755 s |
| Sampled peak reranker process RSS | 687 MiB | 1,649 MiB |
| Required evidence complete | 59/59 | 59/59 |
| Admitted-context relevant recall | 0.9661 | 0.9661 |
| Admitted-context nDCG@8 | 0.9151 | 0.9271 |

llama.cpp changed the admitted order for 67 queries and the set for 55.
Its ranking metric improved at the cost of higher measured latency and
process RSS. MLX remains the default. The fixed-candidate replay does not
measure the 2-second full-preparation target or total system memory.
The experiment files are under `.local-knowledge/llama-rerank/`. The
temporary server was stopped after the replay.

### BGE Alternative

The same fixed-candidate protocol evaluated GPUStack's BGE reranker v2 M3
Q4_K_M GGUF with llama.cpp 0.9.0. Model revision
`3093af03b1a635e67b084b1d8c03c5f5e020fd05` passed SHA-256
`e186a244ed455b4ab66ec64339ce7427a6ae13f5c0b5e544de96e50f0f8b3673`.
The server used a 2,048-token physical batch limit for the encoder.

Four repeats per short case produced stable rankings. B2 retained both
required passages at ranks one and two and its median fell from 1.094 s
to 0.675 s. MX04 retained its first passage and its median fell from
1.512 s to 0.990 s. Across all 68 cases, BGE reduced rerank-and-pack p50
to 0.749 s and p95 to 1.055 s. Sampled peak reranker RSS was 629 MiB.
BGE was faster on all 68 queries, retained 59/59 required-evidence sets,
and reached nDCG@8 of 0.9177. Relevant recall moved from 0.9661 to 0.9633.
The admitted order changed on all 68 cases and the admitted set on 62.
BGE is the preferred candidate for a full-preparation trial with live local
retrieval before any default change. The loopback server stopped after
the replay. Reports are under `.local-knowledge/llama-rerank/`.

The full-preparation comparison replayed all 68 questions through BM25, MLX
dense retrieval, fresh Chroma indexes, fusion, reranking, and evidence packing.
The two backends produced identical ordered candidate lists before reranking.
Both used the existing top-eight and reference budget.

| Full preparation | MLX Qwen | llama.cpp BGE |
| --- | ---: | ---: |
| Warm p50 | 1.424 s | 0.796 s |
| Warm p95 | 3.279 s | 1.072 s |
| Queries above two seconds | 12/68 | 0/68 |
| Required evidence complete | 59/59 | 59/59 |
| Admitted-context nDCG@8 | 0.9151 | 0.9177 |
| Admitted-context relevant recall | 0.9661 | 0.9633 |
| Peak simultaneous sampled process RSS | 2.19 GiB | 2.35 GiB |

The BGE RSS figure sums the Python process and loopback server at each sample.
This is a process-level measurement and may count shared pages twice. Retrieval
p95 was 0.429 s in the MLX run and 0.063 s in the BGE run despite unchanged
retrieval code, so the full-run delta cannot be attributed solely to reranking.
The fixed-candidate replay independently measured a rerank-and-pack p95 drop
from 1.666 s to 1.055 s. BGE met the warm preparation target in this replay.
The experiment used a local-only adapter and stopped its server after the run.
Results are under `.local-knowledge/i2-live-reranker.9lu1Do/`.

### Local BGE runtime

The UI resolves the verified GGUF under the prepared model root, finds
`llama-server` on PATH, and owns the authenticated offline loopback child.
Cancelling a turn closes its in-flight HTTP request. A reranking failure
records `knowledge_unavailable` and retains the user's prompt. The UI reaps
the child on graceful shutdown.

Browser regression with the actual GGUF covered retrieval, citations, session
isolation, and cancellation. Process checks verified graceful SIGTERM shutdown
and persistence of a failed turn after the child was killed.

The default setup was also verified with a fresh Python environment, fresh
GDUT and model downloads, and the installed Homebrew llama.cpp 0.9.0. The
first run built its own index, selected BGE without overrides, and passed the
offline browser regression. Starting with an empty model directory printed
the preparation command.

For development comparisons or migration, prepare the earlier MLX Qwen
reranker with `python examples/prepare_mlx.py --mlx-reranker` and launch with
`--reranker mlx`. Changing backends invalidates cross-backend evidence reuse.
The BGE launch also accepts explicit `--bge-model PATH` and
`--llama-server PATH` overrides for development.

### Representative answer acceptance

Use the fixed GDUT snapshot and the exact B2, B8, and B10 questions in
`tests/fixtures/gdut_cases.json`. Submit each in a new UI conversation using
**Require evidence**, with the default BGE pipeline. Record the answer
provider/model, knowledge revision, case ID, saved turn status, cited source
locations, and a pass or fail with the supporting excerpt or missing claim.

| Case | Pass condition |
| --- | --- |
| B2 | Covers the responsible person, administrator, contact details, service and purpose from P1 clause 5, and the device and environmental requirements from P1 clause 6. Both clauses are cited. |
| B8 | Says to contact the network center to unbind first, then rebind. Cites the recovery prerequisite in S3 question 4 and the binding instructions in S2. |
| B10 | States that the available material does not specify a processing time. Gives no invented deadline and does not infer that no deadline exists anywhere. |

All three saved turns must pass. Review the cited text against each material
claim and confirm that the turn and its available citations remain visible
after reload. A valid citation ID only establishes that evidence was admitted.
A failed validation, retrieval failure, or fabricated claim fails the case.
Keep the corpus and retrieval settings fixed.

Authorized live run, 2026-11-11: DeepSeek `deepseek-flash`, default BGE,
knowledge revision `f7b2f393e5b35ad492f0ae45945ab06f806ae431074678749c658a0c9dc78731`.
Each case ran once in a fresh conversation. All three turn records were
present on disk, and the prompts reappeared after browser reload.

| Case | Outcome | Source review |
| --- | --- | --- |
| B2 | Pass | The requested application details are supported by P1 clauses 5 and 6. The answer also includes supported but unnecessary details about maintenance, installation, and eligibility. |
| B8 | Pass | S3 question 4 establishes that the network center must unbind the token first. S2 supports QR binding and entry of the six-digit code. |
| B10 | Fail | The turn persisted as `invalid_knowledge_answer` after one lookup. The validator reported `invalid_field_values` at `$`, which points to an answer-level consistency check. The raw output was discarded, so the exact field combination is unknown. |

The follow-up adds a request-only example for insufficient evidence after
retrieval. The validator logs and persists field names with safe consistency
codes, including `unexpected_citations`, `unexpected_gap`, `missing_gap`, and
`knowledge_basis_required`. Raw invalid output is discarded.

The scripted B10 regression retrieves related application material, returns
`insufficient_evidence` with a concrete gap, and restores the completed turn
from disk. It verifies the output contract and persistence.

Authorized live B10 retest, 2026-11-11: DeepSeek `deepseek-flash`, default BGE,
and the same knowledge revision. One lookup admitted P1 clause 4, which
describes approval and subsequent implementation without specifying a deadline.
The completed answer reported `insufficient_evidence` and explicitly identified
the missing processing time. It gave no number of days. The saved answer and
the evidence gap were visible after restarting the UI. B2 and B8 retain their
earlier passing results. The three representative cases meet the I2 acceptance
criteria.
