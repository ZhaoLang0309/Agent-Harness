# Local MLX RAG Pipeline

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
| Reranking | ModelScope `mlx-community/Qwen3-Reranker-0.6B-4bit`, revision `97081c0f6b8fda5b03b8c1c0d2ac64ffc8187ce6`; official yes/no logit margin, stable fused-order ties |
| Context | Select reranked top-8, reuse whole-unit packer with 4000 estimated reference tokens; final request keeps the existing 16000-token estimate limit |
| Answer | Existing configured answer provider, evidence-only instructions, validated JSON envelope and admitted-ID checks |
| Experience | Existing UI conversation, source text/location/link, cancellation, completed-history persistence and visible failures |

The model manifest is packaged in `rag/models.json`. The preparation command
downloads only these pinned ModelScope files, checks size/SHA-256 and atomically
publishes each verified file. Inference loads local paths only, without remote
code. The BGE conversion's sample mean pooling is not used: BGE-M3 dense uses
CLS. Only dense output is implemented, not sparse or ColBERT modes.

One small MLX adapter handles each model. Reranking processes one pair at a time
to bound activation memory and check cancellation between pairs. Qwen's standard
vocabulary projection is applied only to the final position needed for scoring;
the local integration check compares it with full-forward logits. The baseline
pair limit is 2048 tokens; BGE's limit is 8192 tokens. Overlong input fails rather
than silently truncating. There is no quantization search, prompt tuning, query
rewrite, score-based refusal threshold or independent model server.

## Start on Apple Silicon

Install the optional dependencies, prepare the sources if not already present,
then download the selected models. Package/model downloads need network access;
model inference is local.

```bash
uv sync --locked --extra ui --extra rag --extra rag-mlx
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_gdut.py --output .local-knowledge/gdut
uv run --locked --extra ui --extra rag --extra rag-mlx python examples/prepare_mlx.py
uv run --locked --extra ui --extra rag --extra rag-mlx agent-harness-ui --demo --knowledge .local-knowledge/gdut/manifest.json --rag-models .local-knowledge/models/mlx --index-dir .local-knowledge/chroma
```

Source preparation refuses to overwrite an existing source directory; skip that
step when the accepted snapshot is already present. Open the authenticated
loopback URL printed at startup. `--demo` uses real local retrieval/reranking but
a scripted answer preview, clearly labeled as such. It makes no answer-model API
call and always reports insufficient evidence for establishing an actual answer.
To use the configured live answer provider, omit `--demo`; doing so makes model
API requests when the user submits a question. No live answer call was made as
part of this delivery.

Plain `--knowledge` without `--rag-models` retains the earlier portable lexical
path for comparison. The MLX path requires Apple Silicon macOS. Chroma belongs
to the generic `rag` extra; platform-specific inference libraries belong to
`rag-mlx`. Normal Harness imports do not load a model or database.

Dependency license note: the installed `mlx-embeddings` 0.1.0 package declares
GNU GPLv3; its license is distinct from the model weights and MLX core. This
baseline does not describe the entire dependency set as permissively licensed.

The vector collection is keyed by corpus, evidence texts/IDs and encoder
identity. Restarting reuses existing document vectors; repeated imports do not
append duplicate evidence. Incomplete imports are rebuilt. Different model or
corpus content uses another collection, avoiding mixed vector spaces. This is
baseline rebuild behavior, not a document-version workflow or incremental sync.
The owning composition context loads models once and releases them after UI
shutdown has joined the active run. Chroma manages its embedded client lifetime.

## Structured Answer Boundary

The final model response must be a JSON object with exactly:

- `status`: `answered` or `insufficient_evidence`.
- `answer`: nonblank user-facing text.
- `citations`: unique IDs from the current admitted evidence.
- `missing_information`: explicit gaps, required for insufficient evidence and
  empty for answered results.

Answered results need at least one citation. Inline `[E...]` markers must also
appear in the citation list. Markdown fences, malformed JSON, unknown fields,
unknown citations and incoherent states are rejected. The UI publishes and saves
only validated results, displaying readable text/citations while retaining the
structured envelope alongside its retrieval snapshot. Raw JSON is not streamed
provisionally. Invalid output produces a visible error, preserves prior completed
history and triggers no automatic replay or repair.

Prompt instructions require applicable conditions/prerequisites, explicit gaps,
current evidence only and untrusted-reference isolation. Existing tools remain
disabled in knowledge mode. Mechanical validation establishes structure and ID
membership, **not semantic truth or citation entailment**. Dense/reranker scores
are not calibrated answerability probabilities.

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
