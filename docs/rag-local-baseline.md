# Local Chinese RAG Baseline: Accepted Requirements and Design Proposal

Updated: 2026-10-30. The learner accepted the fixed sample batch and continued
requirements/design. This document narrows E3/I2 to one complete behavior:
answer from configured local sources with inspectable citations.
The learner subsequently authorized R1 implementation. Product code and optional
dependencies are implemented below; real model API calls and Git commits remain
unauthorized. P13 remains paused. UI4 retains its separate
experience-review checkbox; the learner explicitly authorized this requirements
work without requiring another UI review.

## R1 Implementation and Verification

Current delivery: the learner requested a complete baseline before component
tuning. The [local MLX RAG pipeline](rag-baseline-pipeline.md) now combines the
unchanged structural chunks with persistent Chroma, hybrid retrieval, Qwen
reranking, constrained structured answers and the existing UI. Earlier R1/R2
results below remain historical checkpoints rather than prerequisites for more
backend/quantization comparison work.

Retrieval metric follow-up (2026-10-30): the [versioned evaluation contract](rag-retrieval-evaluation.md)
adds real non-LLM Ragas ID precision/recall and graded nDCG over the four saved
R2c reports. Independent relevance judgments preserve original required labels;
empty/unjudged rules, stage boundaries, denominators and post-hoc review limits
are explicit. No retrieval/model rerun or production default change occurred.

Implemented on 2026-10-29, ready for learner review. R0 local preparation and R1
offline engineering verification are complete; broad RAG effectiveness is not
established. I2/E3 remain open for review and further agreed slices.

- Preparation: examples/prepare_gdut.py fetches only the four selected pages, or
  reads saved HTML with --html-dir. It keeps raw HTML, extracted text, SHA-256
  hashes and capture warnings under .local-knowledge/gdut (Git-ignored). The
  observed corpus has 24 clauses, three platform sections, one binding procedure
  and five FAQ units: 33 total. A policy-preamble extraction defect was reproduced
  and fixed without adding query-specific hints.
- Retrieval: BM25S 0.2.14, jieba 0.42.1, Beautiful Soup 4.15.0; dependency versions
  are in uv.lock. Matching document/query tokenization uses NFKC, lowercase, jieba
  search mode, HMM=False and removal of punctuation-only tokens. Lucene BM25,
  k1=1.5, b=0.75, top_k=8; only positive-score candidates are retained.
- Context: whole-unit admission under a 4000 estimated-token reference limit.
  The final runtime request is checked separately against 16000 estimated input
  tokens, including history, tools, instructions and reference wrapping. Estimates
  use the existing UTF-8/4 heuristic, not provider-exact tokenization. There is no
  fixed-length split, overlap, embedding, reranking or external vector service.
- Integration: generic reference_text on both runtime drivers decorates only
  request copies; the stable system prompt and stored original user messages
  remain intact. Estimation/compaction include transient evidence at every step.
  Knowledge-mode tools are empty in code; source instructions cannot grant access.
- Browser: --knowledge loads a bounded local manifest. Source cards show admitted
  text, location, version and provenance; candidate scores/omissions are separate.
  Unknown/missing citation IDs are flagged. “Cited” means an identifier was used,
  not that semantic support was verified. There is no arbitrary file/URL fetch
  endpoint. Source HTML is never rendered.
- Ownership: retrieval uses an owned worker joined on cancellation. Plain-agent
  and knowledge sessions are partitioned by workspace and corpus fingerprint.
  Knowledge sessions atomically save conversation and the last 20 source records
  in a UI-specific envelope; the generic version-1 session format is unchanged.
  Restart restores completed snapshots only and never resumes interrupted work.

Offline verification: 681 Python tests pass in the checkout and against a
source-rebuilt wheel installed outside the checkout, with no skipped tests.
Real BM25 checks admit all required evidence for B1-B9, including both B2 clauses
and B8 sources. B10 remains an insufficiency case; retrieval coverage does not
validate a generated response. Browser checks cover source expansion, original
input, refresh, empty retrieval, new-session isolation, cancellation and 320/768/
1280-pixel layouts. Packaging excludes local snapshots, .codex and notebook.md.

The explicit --demo knowledge mode displays retrieved excerpts without invoking
a model. Real-model correctness, faithfulness, refusal behavior, prompt-injection
resistance and latency/capacity remain unmeasured. Tests enforce code boundaries
and controlled-model behavior rather than claiming those outcomes. The initial
ten cases are development specifications, not a held-out benchmark.

Run the preparation, coverage check and offline preview commands in the
[README](../README.md#local-knowledge-answers). examples/check_gdut.py accepts a
manifest plus --cases and an optional --report path; reports remain outside the
runtime corpus. No public source is downloaded during the offline test suite.

## R2a: Retrieval Diagnosis Before an Upgrade

Started on 2026-10-30 following the learner's R1 risk review and R2 request.
R2a is implemented; production retrieval is unchanged. This focused development
check does not resume P13 or call models.

R1 audit found one presentation defect: external task cancellation during
retrieval joined the worker but left the source status as retrieving. A regression
assertion reproduced it; the controller now records cancelled. R1's remaining
limits do not block offline diagnosis: real-model answer quality/refusal behavior
are unverified, token estimates are approximate, and the text-only adapter is
scoped to the selected sources. Eight candidates/admissions are also embedded in
the UI snapshot schema; a future larger pool requires a contract/test update.

The suite combines the ten R1 cases with tests/fixtures/gdut_r2_cases.json:
12 paraphrases, two additional unsupported questions and one underspecified
question. Total: 25 cases, 21 answerable, three unanswerable, one clarification.
These are author-created, already-inspected development cases, not held-out or
externally validated annotations. No original source text is redistributed.

examples/diagnose_gdut.py records corpus/case/code hashes, versions, settings,
tokens, per-required-unit ranks, candidates and admitted IDs. Labels must resolve
to exactly one source unit and are never indexed. Attribution distinguishes no
positive match, below-cutoff ranking and budget omission. Recall is averaged per
question; complete coverage requires all supporting units. Non-answerable cases
are excluded from recall denominators and do not automatically test refusal.

Frozen corpus fingerprint:
f7b2f393e5b35ad492f0ae45945ab06f806ae431074678749c658a0c9dc78731.
The 33 units, top_k=8, reference budget=4000 and tokenizer/BM25 settings are unchanged.

| Metric on 21 answerable development cases | Result |
| --- | --- |
| Mean required-unit recall@1 / @3 / @8 | 61.90% / 78.57% / 95.24% |
| Complete evidence coverage@1 / @3 / @8 | 57.14% / 76.19% / 95.24% |
| Complete final-context admission | 20/21 (95.24%) |
| MRR@8, first supporting unit | 0.7635 |
| Required units admitted / below cutoff | 24 / 2; no budget omissions in this run |

P02 asks: “我们部门计划把服务器放到学校机房，需要交代哪些人员和硬件信息？”
Required clauses 5/6 rank 13/25, below the cutoff; onsite maintenance and other
clauses rank ahead. B2's related original query retrieves them at ranks 4/8.
Extraction is intact: this supports a lexical paraphrase/ranking hypothesis,
not a conclusion about hallucination or which replacement will work.
All original B1-B9 required evidence remains covered.

Run without network/model calls:

```bash
uv run --locked --extra ui --extra rag python examples/diagnose_gdut.py .local-knowledge/gdut/manifest.json --cases tests/fixtures/gdut_cases.json --cases tests/fixtures/gdut_r2_cases.json --report .local-knowledge/gdut/r2-diagnostics.json
```

The command succeeds when diagnosis completes even if retrieval misses evidence.
Invalid labels/IDs/inputs fail. Reports stay in the ignored local directory.
Timing fields measure local preparation, not model or concurrent-service latency.

Audit/diagnostic verification: 687 offline tests pass without skips in the checkout
and against a source-rebuilt wheel outside the checkout. Six new diagnostic tests
cover partial multi-unit recall, cutoff/budget/zero-match attribution, denominator
handling and invalid labels. No layout changed; cancellation is tested through
the real async controller.

### R2b Execution Results — Complete

The frozen local comparison completed on 2026-10-30. BGE-M3 passes the accepted
resource gates on this machine and improves cross-language retrieval, but does
not resolve P02 or strict case-sensitive matching. Experiment acceptance is
complete; production promotion is not approved. The UI default remains BM25.

The 2026-10-30 investigation reproduced the exact original download command
through the installed context-mode routing function without executing it. Its
curl/wget detector treats the `--transport curl` argument as a shell download
and replaces the entire command with an echo containing routing instructions.
The downloader itself contains no such instruction. The earlier description
of an approval misclassification was incorrect: the hook changes the input
before approval. See the documented
[PreToolUse rewrite behavior](https://learn.chatgpt.com/docs/hooks#pretooluse).

The project-level `hooks.state` disables were ineffective: Codex reads hook
state only from user and session-flag layers, as implemented in
[hook state configuration rules](https://github.com/openai/codex/blob/main/codex-rs/hooks/src/config_rules.rs).
With explicit learner approval, only the six context-mode hook states in the
user config were set to disabled; other hooks and approval/sandbox settings
were retained. A fresh local app-server `hooks/list` read confirmed all six
disabled and both code-review hooks enabled, with no hook errors or warnings.
That diagnostic created no thread and made no inference request.

After another client restart the original download passed normal approval.
Hugging Face transfers were slow and its CDN intermittently failed TLS handshakes.
The learner explicitly authorized switching to the
[BAAI ModelScope repository](https://www.modelscope.cn/models/BAAI/bge-m3).
ModelScope commit e44369c5623cc146f016da906583db4ee0e3488d publishes the same
SHA-256 values for all ten runtime files as the selected Hugging Face artifact.
The script pins both source revisions, verifies those ten hashes, and records
the actual download source separately from the canonical model identity.
It can reuse matching local files and download weights in at most eight parallel
32-MiB ranges. All 68 range responses and the assembled full-file hash passed.
Certificate validation, normal approval and sandbox policy were retained.

The frozen new groups contain 19 English-to-Chinese/mixed/unsupported queries
and 12 exact-string queries over 12 fictional documents. Combined with the old
25 queries there are 44 GDUT and 12 fictional queries, measured separately.
tests/fixtures/r2b_freeze.json pins input hashes and recipe; its SHA-256 is
4d63878461a5c526f295e055b71d5eb90d8078d7fc91757450f435b882e9e3c0.
No labels were changed after inspecting rankings.

Model revision: 5617a9f61b028005a4858fdac845db406aefb181.
Official metadata gives pytorch_model.bin size 2271145830 bytes and SHA-256
b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38.
The downloader checked that hash before publishing artifact.json; the runner
checked all local artifact hashes again. Model loading and inference succeeded
with weights_only=True, trust_remote_code=False and local_files_only=True.

Reproduce artifact preparation and the isolated experiment from the repository:

```bash
python examples/download_bge_m3.py --transport curl --source modelscope --workers 8
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python examples/compare_bge_m3.py .local-knowledge/gdut/manifest.json --output .local-knowledge/r2b-reproduction
```

Install the rag and rag-dense extras first. The output directory must be new.
The optional first command downloads static weights; the second uses local files
only. Neither calls an external inference API.

rag/dense.py implements token-length preflight without truncation, vector checks,
normalization and exact cosine search. examples/compare_bge_m3.py uses separate
offline workers, records code/input/model identity, and measures process-cold
initialization, indexing, warmed batch-1 preparation and peak RSS. Its parent
samples RSS and terminates an over-4-GiB worker. The actual experiment exercised
both offline workers and parent monitoring; neither exceeded the limit, so this
run did not exercise the over-limit termination branch.

Final results under the frozen CPU recipe (3 rounds, 168 timed requests per backend):

| Metric | BM25 | BGE-M3 |
| --- | --- | --- |
| Original Chinese complete evidence admission | 9/9 | 9/9 |
| Chinese paraphrase complete admission | 11/12 | 11/12 |
| English-to-Chinese complete admission | 4/10 | 10/10 |
| Mixed-language complete admission | 5/6 | 6/6 |
| Fictional exact-string top-1 / complete admission | 11/12 / 12/12 | 11/12 / 12/12 |
| Confusable source before required source | 1 exact case (EX09) | 1 exact case (EX10) |
| Warm preparation p50 / p95, including evidence packing | 0.123 / 0.171 ms | 46.91 / 55.54 ms |
| Native process peak RSS | 200.50 MiB | 2058.30 MiB (2.01 GiB) |
| Resource gates: peak <=4 GiB, p95 <=500 ms | Pass | Pass |

The final report is .local-knowledge/r2b-final-run/comparison.json, with separate
backend JSON/logs. The initial complete comparison is retained at
.local-knowledge/r2b-modelscope-run; it produced identical quality decisions,
BGE p95 50.29 ms and peak 2.04 GiB. The final rerun added actual runtime
device/dtype/thread checks to the report; it is not a selected best timing run.
Both use the same frozen hashes. Earlier BM25-only diagnostics are retained.

The final BGE report confirms CPU FP32, four compute threads, one interop thread
and 567,754,752 parameters (2,271,019,008 parameter bytes). GDUT maximum document/
query lengths are 374/30 tokens; fictional lengths are 37/23, including metadata
and special tokens. No input reached 8192 or was truncated. Cold-process model
initialization took 3.827 s, separate from 0.965 s integrity checking; GDUT/exact
indexing took 2.332/0.319 s. BM25 indexing took 0.375/0.246 s, including lazy
tokenizer initialization. Filesystem caches were not flushed. Peak RSS on this
small workload is not the model's full address-space size or a large-corpus
memory guarantee. These are local batch-1 numbers, not concurrent service SLOs.

Case review prevents interpreting aggregate gains as a replacement decision:

- P02 still misses complete evidence: P1 clauses 5/6 move from BM25 ranks 13/25
  to BGE ranks 9/6. Clause 5 is outside the unchanged top-8, not removed by the
  context budget. No labels, cutoff or budget were tuned after observing this.
- EX09 (`AuthX`) improves from rank 2 to 1, but EX10 (`authx`) regresses from
  rank 1 to 2, with the confusable uppercase field first. Both totals remain
  11/12; neither retriever guarantees strict identifier matching.
- Original Chinese complete admission remains 9/9, while complete top-1 moves
  from 6/9 to 5/9. Coverage, early ranking and first relevant reciprocal rank
  measure different behavior; the per-case report retains all of them.
- Five unsupported and two clarification queries are excluded from answerable
  recall. Dense admits eight neighbors for each, which proves no refusal or
  evidence-sufficiency behavior. Answer generation, hallucination and citation
  entailment were not evaluated. Related translations remain grouped by intent.

Installed optional dependencies: Sentence Transformers 5.7.0, PyTorch 2.15.0,
Transformers 5.22.0 and psutil 7.2.2, locked under rag-dense. 702 offline tests
pass without skips in the checkout and against a source-rebuilt wheel outside
it; tests never download weights or execute real inference. Packaging includes
the runner, frozen groups and tests, excluding local sources, reports, weights
and private files. The production UI remains BM25; no Git commit or external
model API call was made. R2b is complete; overall I2 and later RAG slices remain open.

### R2b Accepted Experiment Contract

On 2026-10-30 the learner accepted local deployment limits as hard gates and
required Chinese semantic retrieval, cross-language alignment and exact-string
coverage to be assessed separately. Chinese-only BGE v1.5 models are no longer
the first deployment recommendation; Chinese benchmark results alone do not
establish cross-language suitability.

The inspected machine is Apple M4 with 16 GB unified memory. BAAI/bge-m3 is the
first experimental candidate, using only its dense output (1024 dimensions, up to
8192 input tokens). It supports multilingual, sparse and multi-vector modes, but
those additional modes are not enabled by this experiment. Official specifications
list approximately 569M parameters and 2.27 GB of weights, not process memory.
Qwen/Qwen3-Embedding-0.6B is the same-scale alternative; multilingual-e5-small
is the lower-resource alternative with a 512-token limit and required query/
passage prefixes. Candidate selection is not promotion to the product default.

References: [BGE-M3](https://bge-model.com/bge/bge_m3),
[Qwen3 Embedding](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B),
[multilingual E5](https://huggingface.co/intfloat/multilingual-e5-small),
[Sentence Transformers backends](https://sbert.net/docs/sentence_transformer/usage/efficiency.html).

Resource gates accepted for the first experiment:
- Embedding process peak memory at most 4 GiB. Weight size is not a substitute
  for measurement. For a CPU reference run measure peak RSS; a later MPS run
  must also account for device allocations without double-counting unified memory.
- Warm batch-1 query embedding plus retrieval p95 at most 500 ms; record device,
  precision, thread settings, representative inputs and sample count. Exclude
  model download, but report cold load and corpus indexing separately. Repeated
  queries used for timing are not additional independent quality examples.
- Precompute document vectors and reuse the loaded model. Check actual tokenizer
  lengths including metadata/special tokens and fail rather than truncate silently.
  Both gates passed in the recorded CPU FP32 experiment above.

Use Sentence Transformers/PyTorch as the reference integration, starting with an
explicit CPU FP32 run. Device/precision optimization is a separate experiment;
do not auto-select a different backend or introduce quantization during quality
comparison. Dependencies, model revision and wheel compatibility with the current
Python 3.13 environment is verified by the recorded local run. A 33x1024 FP32 vector matrix is only
132 KiB, excluding metadata; exact in-memory similarity search is sufficient for
this experiment, with no vector database or service required.

Freeze the 33 GDUT units, original evidence text/locations, title-location-body
retrieval inputs, top-8 output and 4000 estimated-token reference budget. Keep
BM25's established preprocessing; dense inputs use continuous text and the
candidate's documented pooling/normalization rather than jieba token lists.
Use one fixed task instruction only if required by that model, never question-
specific gold hints. Record model/tokenizer revisions and index identity.

The test groups to freeze before running the candidate are:
1. Existing Chinese originals/paraphrases, with B1-B9 coverage retained and P02
   both-clause coverage tracked alongside all regressions.
2. English questions over the same Chinese GDUT evidence, plus mixed-language
   questions. Report these separately: CAS/aTrust appearing in Chinese text does
   not demonstrate cross-language alignment. Chinese-query/English-document
   capability remains untested until a separate English-source group is prepared.
3. Exact-string/confusable-name cases. Use original fictional engineering text
   for identifiers or near-matches absent from GDUT, in a separate corpus/group
   shared by both retrievers. Keep raw text and spelling; BM25 normalization and
   token overlap do not themselves guarantee strict identifier/boundary matching.
4. Unsupported/ambiguous queries, reported separately from answerable recall.
   A dense nearest neighbor is not evidence sufficiency. Do not reuse BM25's
   positive-score rule or an uncalibrated cosine threshold as an answerability test.

Keep the original 25 cases as development data. Freeze and version separate new
queries/labels before inspecting candidate rankings; group translated/paraphrased
variants by intent so they are not presented as independent generalization proof.
Any later tuning on this new set changes its status to development data. The new
groups were frozen before candidate rankings; both backends are now measured.

Experiment acceptance: reproducible inputs, no truncation, correct vectors,
stage-level evidence metrics and resource measurements, whether or not dense wins.
Default-promotion acceptance is separate: no critical regression, useful gains on
new queries in the required language groups, and both resource gates satisfied.
Exact-string coverage must have an explicit lexical/exact-match path and tests;
dense success alone cannot justify deleting BM25. Production routing/fusion or a
new strict-match rule remains a subsequent design decision, not part of this
single-path experiment. No claim of generated-answer quality is authorized.

Alternative: a larger BM25 pool plus reranking. Reordering only the existing
top-8 cannot recover ranks 13/25; pool size and cost belong to a separate
experiment. No hybrid strategy, reranker or production default change is selected.

### R2c Accepted Scope and Implementation Plan

The learner accepted a bounded hybrid-retrieval experiment after reviewing the
distinction between rank fusion and a model reranker. Combine the existing
BM25S and local BGE-M3 results before the unchanged context assembler. Do not
add a model reranker, strict-identifier routing, query rewriting, a vector
database, a new retrieval framework or UI integration in this slice.

Fixed RRF means fixed experiment parameters, not an immutable product policy:
equal route weights, rank constant 60, one-based ranks and no query-specific
adjustment. A candidate contributes only for routes in which it appears.
Duplicate evidence is merged by evidence ID; contributions from both routes
are retained. Stable corpus order resolves score ties. Raw route scores remain
diagnostic data and are not added together. This follows the standard
[RRF definition](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion),
not a new fusion algorithm.

The main candidate collects up to 16 results per route, then returns top-8 to
the existing 4000-estimated-token evidence packer. A second candidate uses up
to 8 per route. Both retain the existing BM25-positive-score behavior and dense
finite-score behavior, without padding an empty route. Both routes must use
the same immutable corpus and evidence identity. Mixed retrieval means combining
independent result sets; the initial local runner need not introduce concurrent
query scheduling. Measure the complete actual execution path, including both
routes, fusion and packing. Corpus/model creation remains outside warm timing.

Compare four fixed configurations: BM25 top-8, BGE top-8, RRF with route windows
8/8 and RRF with windows 16/16. Keep the R2b model artifact, CPU FP32, four
compute/one interop thread, warmup/timing recipe, final top-8 and context budget.
Each measured query calls each participating route once without cached query
embeddings. Peak process RSS must remain <=4 GiB and full warm preparation
p95 <=500 ms; do not report only the fusion function's latency.

Required observations distinguish route recall, union recall, fused top-8
coverage and actual context admission. Record per-route ranks/raw scores, RRF
contributions, fused rank, omission reason and candidate overlap. Focused case
checks include P02 and the EX09/EX10 case-sensitive pair. All previously inspected
56 queries are now design/development diagnostics, not an untouched validation
set. Preserve their original files/hashes and R2b results. Before inspecting
hybrid rankings, freeze the R2c recipe and any separately reviewed new validation
queries, with intent-family grouping and source labels. Product-promotion claims
require separate validation; repeated timings are not additional quality cases.

Experimental delivery passes when all four configurations are reproducible,
stage attribution and resource measurements are complete, and every regression
is reported, even if RRF does not win. Promotion is a separate decision: retain
original Chinese coverage 9/9, paraphrase 11/12 and the dense language gains
(English 10/10, mixed 6/6), pass resource limits and resolve or explicitly accept
critical per-case regressions. Exact-string totals alone cannot justify promotion.
P02 improvement is a diagnostic target, not an assumed benefit of a larger pool.
No answer-generation, refusal or citation-entailment claim follows from recall.

A route exception fails that experimental query; do not silently substitute a
single-route result and label it hybrid. A successful empty result is distinct
from a failed route. Cancellation stops subsequent stages and propagates; do
not publish a partially fused success. Reuse existing reference types and
context packing, with a small separate fusion trace rather than changes to the
runtime or citation schema.

Accepted implementation order (all four steps delivered; experiment complete):

1. Freeze recipe and validation inputs before hybrid rankings. Add R2c fixtures
   and integrity tests without changing R2b fixtures or previous reports.
2. Add standard rank fusion and the minimal contribution records in
   src/agent_harness/rag/hybrid.py. Test merge identity, absent/empty routes,
   one-based contributions and deterministic ties using synthetic rankings.
3. Compose the existing retrievers through that module's search/prepare boundary.
   Reuse Corpus, Evidence, Hit, EvidenceContext and pack_evidence. Test original
   query preservation, same-corpus enforcement, unique context admission,
   cancellation and error propagation without real model inference.
4. Add examples/compare_hybrid.py and focused diagnostic tests. Reuse the existing
   experiment's artifact checking, offline setup and resource limits rather than
   copying a second measurement harness. Run local comparison only after the
   recipe is frozen; report all four configurations and update this document.

#### Input Freeze Delivery

On 2026-10-30 the next-step assignment delivered tests/fixtures/r2c_freeze.json,
r2c_gdut_cases.json and r2c_exact_cases.json. The protocol SHA-256 is
34b178cbdbe0bb2974914b9a50a3cfc4f5bea0eaf083e6c1d080373ce12e4727.
It pins the unchanged R2b freeze, its five input files and both new query files.
No hybrid ranking, embedding inference or parameter tuning preceded this freeze.

| Split | Corpus | Queries | Answerable | Role |
| --- | --- | --- | --- | --- |
| GDUT development | Existing 33 units | 44 | 37 | Previously inspected |
| Exact development | Existing 12 fictional units | 12 | 12 | Previously inspected |
| GDUT new-query validation | Same 33 units | 10 | 8 | Frozen before hybrid rankings |
| Exact new-query validation | Same 12 fictional units | 2 | 2 | New wording in known intent families |

The twelve new queries contain three Chinese questions, three English questions,
two mixed-language questions, two fictional identifier questions, one unsupported
backup-retention question and one unspecified-problem clarification. Expected
answer boundaries are annotations in each case's note; only question text is
retrieval input. Required labels were checked against the actual local evidence
units without invoking a retriever. Clause 18 is the only backup mention in the
selected corpus and supplies no retention period. No external sources or source
text changes were used to manufacture answers.

Provisioning and security-duty questions each have Chinese/mixed variants grouped
by intent. The two identifier queries retain R2b's field-case/client-name families.
The new GDUT answerable questions cover six intent families, not eight independent
tasks. All queries share known corpora; they are limited frozen validation, not a
blind corpus benchmark or proof of generalization. Labels can be reviewed before
execution; any correction requires a versioned re-freeze before inspecting results.

Warm each unique corpus once using the five declared development query IDs; do
not warm separately for the two-query exact-validation split. Each configuration
then times all 68 queries for three rounds: 204 measured preparations. Index each
unique corpus once per isolated configuration worker. Keep timing samples and
quality metrics separated by split/language, with intent relationships explicit.
Report 816 total timed requests across four configurations as repeated timings,
not 816 independent tasks.

tests/test_r2c_freeze.py validates file integrity, recipe continuity, declared
configuration windows, group counts/roles, unique questions/IDs, warmup membership,
intent grouping and fictional evidence labels without real model inference.
All 705 offline tests pass. The source archive contains byte-identical copies
of all three new fixtures and their test module; local/private artifacts are
excluded. Existing checked task records and project config are preserved.
No hybrid functional code, model execution, default change or Git commit is part
of this input-freeze delivery.

#### Rank Fusion Delivery

On 2026-10-30 the next assigned slice delivered the pure fuse_rankings function
in src/agent_harness/rag/hybrid.py and 14 synthetic checks in
tests/test_rag_hybrid.py. It imports no encoder or retriever and performs no I/O.
The caller supplies the canonical Corpus and ordered route Hit sequences.
RankContribution records the route, one-based rank, raw score and individual
RRF contribution. FusedHit wraps the existing Hit plus an immutable tuple of
contributions; its Hit score is the sum of rank contributions, not a similarity
or answer-confidence score. The returned tuple is the entire sorted union;
the later composer applies the final top-8 cutoff and context budget.

Equal-value evidence copies resolve to the canonical corpus object. Unknown IDs,
conflicting evidence content/versions, duplicate corpus IDs and repeated IDs
within a route raise ValueError. Cross-route occurrences contribute once per
route. Missing or successful empty routes add no contributions. Finite zero or
negative raw scores are retained, while nonnumeric/nonfinite scores are rejected.
The fusion layer never applies BM25 or dense admission rules to another route.
Corpus order breaks fused-score ties; canonical route ordering and math.fsum
make diagnostics stable across mapping insertion orders. Inputs and earlier
results remain unchanged across calls.

The focused tests and all 719 offline tests pass. The source-rebuilt installed
wheel passes the same suite outside the checkout. No R2c frozen query has been
run through retrieval. This verifies fusion mechanics only, not mixed retrieval
quality or resource limits. A missing route in this pure function is not a
fallback policy: the future composer must propagate route exceptions rather
than turn them into empty success. Retriever orchestration, cancellation and
stage-level experiment execution remain the next slices. Product defaults,
model artifacts and frozen input hashes are unchanged; no model API or Git
commit is part of this delivery.

#### Retriever Composition Delivery

On 2026-10-30 HybridKnowledge was added to the same optional hybrid module.
It consumes caller-owned retrievers through a small structural Retriever
protocol; it does not create or close models, indexes, threads or other resources.
Its corpus, child references and experiment settings are frozen. Construction
and query boundaries check full corpus equality, including fingerprint, ordered
evidence and content; equal copies are valid, while a fingerprint alone is not
sufficient. Child corpus changes during retrieval fail the query.

search and prepare retain the existing tuple-of-Hit/EvidenceContext contracts.
search_detailed returns the full fusion trace; prepare_detailed returns an
immutable HybridPreparation containing both the final context and full ranking.
Diagnostic consumers should use prepare_detailed once rather than call prepare
and then search again. Each request passes the original query to BM25 followed
by dense retrieval exactly once, using candidate_window independently of the
final top_k. Oversized child results are errors, not a silently expanded pool.
Existing full-unit packing and citation checks are reused. The packer's own
empty-envelope check rejects impossible budgets before query encoding; packing
may skip a large unit and admit a later smaller one under the same budget.

Successful empty routes remain successful empty results. Route exceptions
propagate without fallback or stale cached success. Cooperative cancellation
checks surround route calls, fusion and final packing; after cancellation no
partial result is published. A running synchronous child call is not forcibly
interrupted; cancellation is observed when it returns. The wrapper owns no
background work requiring cleanup and retains no last-query trace or shared
request cancellation token.

tests/test_hybrid_knowledge.py adds 23 checks for unchanged query text, one-pass
diagnostics, fixed windows, corpus consistency, budget/citation behavior, empty
results, error propagation, cancellation boundaries and overlapping-request
isolation. One small synthetic integration uses the actual BM25 and DenseKnowledge
classes with a substitute encoder; it verifies interface compatibility and one
query encoding without loading BGE weights. Concurrent checks use substitutes;
they do not certify arbitrary injected retrievers or real BGE concurrent serving.
All 742 offline tests and the source-rebuilt installed suite pass. Frozen R2b/R2c
inputs, product defaults and project config are preserved. No frozen hybrid
rankings, real model inference, external model API or Git commit are part of this
delivery. Next implement the isolated four-configuration experiment and stage
diagnostics before measuring retrieval quality and resources.

#### R2c Execution Results — Complete

On 2026-10-30 examples/compare_hybrid.py completed the four frozen configurations
using the existing local artifact. examples/diagnose_hybrid.py collects context
and candidate traces in one pass, then computes label-based metrics without
another retrieval. All four workers report the same frozen recipe hash and
implementation hashes. No source, label, pool size, RRF constant, context budget
or resource limit was changed after inspecting results.

Reproduce validation and execution from the repository with the existing local
sources and model artifact:

```bash
python examples/compare_hybrid.py .local-knowledge/gdut/manifest.json --validate-only
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 python examples/compare_hybrid.py .local-knowledge/gdut/manifest.json --output .local-knowledge/r2c-reproduction
```

The output path must be new. Each configuration creates its two corpus indexes
once in a dedicated process, warms the declared five queries per corpus, then
times 204 preparations (68 queries x 3 rounds). The first round supplies quality
observations; subsequent rounds must retain candidate ranks and context admission.
Trace export and label diagnosis are outside the timing interval. Query encoding,
all participating searches, fusion, immutable result creation and context packing
are inside it. No query embeddings are cached and no extra diagnostic search is
performed. These are 816 repeated timing samples, not 816 independent tasks.

| Metric | BM25 | BGE-M3 | RRF 8/8 | RRF 16/16 |
| --- | --- | --- | --- | --- |
| Development original Chinese complete admission | 9/9 | 9/9 | 9/9 | 9/9 |
| Development Chinese paraphrase complete admission | 11/12 | 11/12 | 11/12 | 11/12 |
| Development English-to-Chinese complete admission | 4/10 | 10/10 | 10/10 | 10/10 |
| Development mixed-language complete admission | 5/6 | 6/6 | 6/6 | 6/6 |
| Development GDUT complete candidate-union coverage | 29/37 | 36/37 | 36/37 | 37/37 |
| Development GDUT complete context admission | 29/37 | 36/37 | 36/37 | 36/37 |
| New GDUT complete context admission | 5/8 | 7/8 | 8/8 | 8/8 |
| Development fictional exact top-1 / complete admission | 11/12 / 12/12 | 11/12 / 12/12 | 11/12 / 12/12 | 11/12 / 12/12 |
| New fictional exact top-1 / complete admission | 1/2 / 2/2 | 1/2 / 2/2 | 1/2 / 2/2 | 1/2 / 2/2 |
| Full warm preparation p95 | 0.178 ms | 51.43 ms | 51.75 ms | 54.02 ms |
| Effective worker peak RSS | 0.196 GiB | 2.069 GiB | 1.934 GiB | 2.045 GiB |
| Resource gates <=4 GiB and <=500 ms | Pass | Pass | Pass | Pass |

Mixed retrieval has a measured complementary gain on R2C-MX02. BM25 supplies
clauses 7/18 at ranks 6/1; dense top-8 supplies clause 7 at rank 4 but omits
clause 18. RRF 8/8 places them at ranks 2/4 and admits both. RRF 16/16 includes
dense clause 18 at rank 12 and places the pair at ranks 2/3. This improves the
new GDUT complete-admission result from dense 7/8 to hybrid 8/8. Correlated
Chinese/mixed variants still belong to their declared intent families.

The remaining failures are explained by observed stages:

- P02 in RRF 8/8 lacks clause 5 in the candidate union and pushes dense's clause
  6 from route rank 6 to fused rank 9. Thus unchanged complete-case totals hide
  a loss of partial evidence relative to dense top-8.
- RRF 16/16 does retrieve both P02 clauses. Clause 5 has BM25/dense ranks 13/9
  and fused rank 9; clause 6 has only a dense contribution at rank 6 and becomes
  fused rank 17. Both miss final top-8. For this case the larger pool resolves
  candidate coverage, but rank fusion does not resolve ordering. Expanding the
  pool alone is not evidence that context quality improves.
- EX10 (`authx`) regresses from BM25 rank 1 to hybrid rank 2. `AuthX` and `authx`
  receive swapped route ranks 1/2 and 2/1, giving the same RRF score
  0.03252247488101534. The specified corpus-order tiebreak puts uppercase first;
  deterministic ordering does not establish correct case-sensitive matching.
  EX09 improves, leaving the aggregate 11/12 unchanged. The new lowercase-field
  query also fails top-1 in all four configurations.
- Nine unsupported/clarification cases are excluded from the 59 answerable-case
  denominators. Nonempty candidates are not evidence sufficiency, refusal,
  generated-answer correctness or citation entailment. No generation was run.

The report is .local-knowledge/r2c-run/comparison.json, with one JSON/log per
configuration. It records full route ranks/raw scores/RRF contributions, union
and context stages, group/language/intent relationships, all timing samples,
model identity, package versions and code hashes. Single-route traces contain
only their frozen top-8 pool; a missing rank means absent from that pool, not
absent from the corpus or necessarily a zero lexical score. R2a/R2b retain their
separate full-ranking diagnostics.

All three dense-using workers confirm CPU FP32, four compute/one interop thread
and 567,754,752 parameters. Maximum GDUT document/query lengths are 374/34 tokens;
fictional lengths are 37/32, all below 8192 without truncation. BGE/RRF8/RRF16
cold-process initialization took 4.137/3.404/3.486 seconds. Filesystem caches were
not flushed. Effective RSS is the greater of native ru_maxrss and parent samples;
differences between runs do not imply a smaller hybrid model. The 4-GiB watchdog
was not triggered in this real experiment. Small-corpus batch-1 latency and RSS
do not establish concurrent serving capacity or long-term memory ceilings.

The runner reuses the R2b artifact checks, percentile/resource gates and process
monitor rather than a second supervision implementation. The shared monitor now
reaps its child even if monitoring initialization fails and recomputes gates
from the effective peak. Offline tests use controlled RSS with real child
processes for termination/reaping checks; they do not require model weights or
the optional embedding stack. All 758 offline tests and the source-rebuilt
installed suite pass; packaging excludes local sources, weights, reports and
private files.

R2c experiment delivery is complete, including reproducible negative findings.
Production promotion remains unapproved: P02 still lacks a complete context and
critical identifier regressions remain. Keep the UI default BM25. The next
bounded design review should address ranking of already retrieved evidence;
reordering only the already-selected top-8 cannot recover P02's fused rank 17.
Review the reranker input pool and cost before choosing a model. Strict
identifier matching remains a separate requirement. A model reranker,
new model selection, strict-match rule and UI integration were not added. These
validation queries are now observed results for future design, not untouched
holdout data for later tuning. Frozen files and R2b reports remain unchanged.
No external model inference API or Git commit was used.

## Accepted Scope and Material Replacement

The learner corrected the selection basis on 2026-10-29: choose the initial RAG
baseline from enterprise-relevant document structures and question types.
The CMRC selection below is retained as auxiliary regression material, not the
primary business corpus or the reason to choose paragraph-level BM25.
The earlier encyclopedia-driven whole-paragraph/BM25 proposal was withdrawn.
After reviewing GDUT structures, the learner accepted a new document-driven
BM25S/jieba baseline below. Whole-paragraph splitting and top-k=3 are not defaults.

Chinese first; program-triggered embedded retrieval supplies attributed evidence
to the existing runtime and browser UI. The primary profile is a small coherent
service-knowledge bundle: policy clauses, procedural steps, platform/login-mode
branches and FAQs. Table-specific coverage is deferred until a suitable source
is selected. Structural evidence units and BM25S/jieba are now accepted for R1;
the extraction mechanics, package versions and numerical limits are recorded
with implementation evidence above. Memory,
autonomous search, workflow engines, hosted capacity and a general knowledge
platform remain deferred. Only the accepted R1 slice was implemented; no real
model calls or Git commits were made.

Gold answers, expected source locations and benchmark labels belong only to
verification, never to source text or runtime retrieval hints.

## Accepted Delivery Progression

On 2026-10-29 the learner accepted a diagnosable end-to-end baseline built from
reusable components, followed by improvements justified by observed failures.
Each stage follows requirements, design, implementation and verification.
The progression was accepted first; the R1 component and integration design
below was subsequently accepted and implemented at the learner's explicit request.

| Stage | Scope | Exit evidence |
| --- | --- | --- |
| R0 | Reproducible source material and cases | Versioned material, extraction review and question/source mappings; completed locally using versioned snapshots; fresh checkouts must prepare their own material |
| R1 | Local material -> units -> one retrieval path -> bounded context -> answer/citations -> browser source view | Extraction/retrieval checks, fake-model integration, cancellation/isolation and inspectable diagnostics; real-model quality requires separate authorization |
| R2 | Failure-driven retrieval improvement | Compare one main change at a time; record evidence coverage, ranking, latency and resource costs |
| R3 | Answer reliability improvement | Compare condition preservation, claim support, citations and evidence-insufficient handling |
| R4 | Scale and operation | Measured needs justify persistence, incremental indexing, permissions, caching, concurrency or a separate service |

Basic evaluation and grounding controls begin in R1. Reranking and a standalone
vector database are not mandatory baseline components. Embeddings are required
only for a retrieval path that uses them. P13 remains paused; focused development
checks do not create an evaluation platform. Ten development questions cannot
establish general enterprise effectiveness.

## Accepted R1 Evidence-Unit and Retrieval Design

The research-reader output exposes clauses and numbered instructions as text,
not consistent Markdown headings; it also includes navigation, banners and image
links. This observation does not establish a product parser or local snapshot.

| Material | Accepted initial evidence unit | Required surrounding context |
| --- | --- | --- |
| P1 | One clause with its subordinate lists | Title, chapter, clause and qualifications; retain the lists in clauses 9/20 |
| S1 | One platform section initially | Browser/computer/mobile applicability, introductory scope and ordered steps |
| S2 | Complete first-binding procedure initially | Local-password scope, authentication prerequisite, binding and final code submission |
| S3 | One FAQ problem with its complete solution | Local-login scope, problem heading, prerequisites and recovery steps |

The learner accepted these boundaries on 2026-10-29. Measure size before subdividing a
long unit; retain parent scope and original step locations when splitting.
Keep citation text/location separate from title/path prefixes used for retrieval.
Never add gold answers or hand-authored relevance hints to indexed text. No fixed
length or overlap is used; implementation fixes top_k=8. Preserve source discrepancies explicitly.

| Single-path candidate | Expected fit | Cost / risk |
| --- | --- | --- |
| Chinese-aware BM25 | Explicit service names, authentication modes and FAQ symptoms | Tokenization/version behavior needs verification; paraphrases may miss evidence |
| Dense retrieval with one Chinese-capable embedding model | Potentially bridges paraphrases | Model acquisition/inference/indexing cost; similar incompatible procedures may be confused |

The learner accepted BM25S with jieba search-mode tokenization as the R1
single-path baseline on 2026-10-29. Document and query tokenization must match;
verify mixed Chinese/Latin terms and installed-version behavior. Rebuild a small
in-memory index from configured local material initially; no standalone vector
database, embedding model or reranker is included. Package versions are recorded
in uv.lock. This is not a superiority claim: compare dense retrieval if observed
paraphrase failures justify it, and reranking if relevant candidates are retrieved
but miss the admitted context. No full RAG pipeline framework is selected.

R1 diagnostics distinguish extracted units, ranked candidates, admitted context
and generated citations. Multi-source cases require all necessary evidence;
one matching document is insufficient. A nonempty retrieval does not make B10
answerable. Citation identifier checks and human claim/support review are
separate; fake-model tests cannot demonstrate real generated-answer quality.

Reusable examples: [BM25](https://docs.haystack.deepset.ai/docs/inmemorybm25retriever),
[embedding retrieval](https://docs.haystack.deepset.ai/docs/3.2/inmemoryembeddingretriever),
and [component/pipeline evaluation](https://docs.haystack.deepset.ai/docs/production-usage).
These references do not select Haystack. Selected component references:
[BM25S](https://github.com/xhluca/bm25s) and
[jieba search mode](https://github.com/fxsjy/jieba/blob/master/README.md?plain=1).

## Accepted R1 Integration Boundary and Delivery Order

Program-triggered retrieval runs on each independent complete user question.
Follow-up reference resolution/query rewriting is deferred. Preserve original
user text for display and session titles. Evidence is untrusted reference data,
not system instructions or an authorization source; source text cannot expand
tool access. This boundary does not guarantee elimination of prompt injection.

Reuse the existing runtime, model factory, cancellation, budgets and browser
composition. The application prepares evidence; the runtime assembles and
estimates each model request; the UI exposes only authorized source views.
Do not create a second model loop or let a retrieval framework own execution.

Code inspection found two concrete integration constraints:
- history.py requires the same system prompt when resuming completed runs;
  do not append changing retrieval evidence to that prompt.
- web/controller.py saves runtime messages and exposes them for conversation
  display; keep original input, per-run evidence and presentation distinct so
  evidence is not shown as user-authored text or reused as current authority.
The implemented reference_text hook and UI knowledge-session envelope resolve
these integration choices; tool-call/result ordering and per-request reference
estimation are covered by regression tests.

| Order | Work package / proposed files | Completion evidence |
| --- | --- | --- |
| 1 | Source preparation and units: new rag/sources.py, rag/schema.py; tests/test_rag_sources.py; a preparation example/manifest outside runtime gold labels | Reproducible user-local material with source identity, version/hash and locations; no full third-party source redistribution assumed. Navigation excluded, clause lists and procedure scope retained |
| 2 | Retrieval and context: new rag/retrieval.py, rag/context.py; tests/test_rag_retrieval.py and tests/test_rag_context.py; optional dependency group in pyproject.toml | Real BM25S/jieba indexing and retrieval against reviewed units; coverage of all required evidence, budget accounting and separate empty/error outcomes; no model calls |
| 3 | Per-run reference integration: history.py, context_preparation.py and runtime entry points only as needed; new regression tests | Original user input preserved, evidence scoped to the run, protocol/history invariants intact; request budgets, cancellation and concurrent-run isolation verified |
| 4 | Browser composition and source view: web/controller.py, web/app.py, web/__main__.py and static assets; existing/new web tests | Question -> retrieval -> answer/citation -> source view; unknown citation identifiers cannot select arbitrary files/URLs; diagnostics separate candidates and admitted context |
| 5 | Integrated acceptance and packaging: regression suite, browser checks and installed-package checks | B1-B9 evidence coverage, B10 insufficiency behavior via controlled model tests, prompt-injection fixture, errors/cancellation and session recovery; real-model claim/support quality remains unverified until authorized |

These are ordered work packages within one R1 delivery, not separate horizontal
subsystems to release. The implementation follows these work packages; transient assembly uses
references.py and runtime_controller.py rather than modifying history storage. Reuse public validation and runtime contracts rather than
introducing parallel types. Gold answers/labels remain test-only. Numeric budget
and retrieval settings must be recorded and reproducible before acceptance.
The table records the accepted dependency order. Implementation and local
verification are now recorded above; accepting the design alone did not complete R0/R1.

## Selected Primary Bundle: GDUT Organizational IT Services

The learner selected Guangdong University of Technology (GDUT) on 2026-10-29.
These four official Network and Information Center pages replace the earlier
Chang'an University candidates. They are a coherent public organizational-service
proxy, not corporate policies or a packaged open-source benchmark.

| Source ID | Official source | Date evidence | Observed profile |
| --- | --- | --- | --- |
| P1 | [广东工业大学服务器托管管理办法(试行）](https://nic.gdut.edu.cn/info/1005/2653.htm) | Document footer: June 2025 | Six chapters, 24 clauses; eligibility, application information, maintenance and responsibilities |
| S1 | [新VPN教工使用说明](https://nic.gdut.edu.cn/info/1210/2686.htm) | VPN index: 2025-10-01 | Browser, computer-client and mobile branches; numbered steps and screenshots |
| S2 | [新VPN二次认证动态令牌初次绑定操作指引](https://nic.gdut.edu.cn/info/1210/2693.htm) | VPN index: 2025-11-07 | First binding after local-password authentication; five steps and screenshots |
| S3 | [新VPN本地登录使用FAQ](https://nic.gdut.edu.cn/info/1210/2694.htm) | VPN index: 2025-11-07 | Five symptom/solution units; password, diagnostics and token recovery |

Dates for S1-S3 come from the [official VPN index](https://nic.gdut.edu.cn/wlaqyyyb/VPN.htm),
not a date field observed in each article. Dates do not establish current validity.
Record a content snapshot/version before implementation. Answers must state what
the selected material supports, without claiming current institutional approval.

All four provide readable HTML text. Screenshots supplement procedures, but
image-only details are outside this first slice; no OCR is assigned. P1 also
offers a PDF, which is unnecessary for the initial text path. This bundle does
not establish substantive table/matrix extraction coverage.

S2 has inconsistent entry-link metadata: visible text shows
https://vpn.gdut.edu.cn while the link target is https://newvpn.gdut.edu.cn/.
Keep the discrepancy in source review; do not silently resolve it or use it as
an authoritative entry-URL answer. S1's unified/CAS authentication and S2/S3's
local-password procedures must retain their separate applicability.

No explicit open-content license was confirmed. Store links, metadata, our
paraphrased analysis and question specifications here; do not redistribute full
pages or screenshots under this repository's license. Decide local snapshot
materialization and permitted distribution before bundling source data. Do not
log in, submit applications, contact staff or execute the described actions.
Research-reader Markdown is not evidence of an implemented product parser.

## Initial Document-Grounded Question Specifications

These are our source-based questions, not official benchmark annotations.
Expected answers are paraphrases limited to this four-document snapshot.
Source locations below must remain inspectable after parsing and retrieval.

| Case | User question | Expected answer and required support |
| --- | --- | --- |
| B1 | 哪些单位可以申请服务器托管，个人服务器可以吗？ | P1 chapter 1, clause 2: in principle university secondary units; external units and personal servers are not accepted. Preserve the scope qualifier. |
| B2 | 申请服务器托管需要准备哪些人员和设备信息？ | P1 chapter 2, clauses 5-6: responsible person, administrator, contacts, service/purpose; brand, model, dimensions, weight and power/space/network needs. Support both clauses. |
| B3 | 服务器托管从哪里申请，提交后就能实施吗？ | P1 chapter 2, clause 4: online service hall hosting workflow; implementation is arranged after approval. Submission alone does not establish approval. |
| B4 | 托管服务器需要到机房现场维护时怎么办？ | P1 chapter 5, clause 15: normally remote management; onsite application and center-staff accompaniment; third-party maintainers are led by hosting-unit staff; entry registration. |
| B5 | 在校外访问图书馆电子资源，一定要下载 VPN 客户端吗？ | S1 section 1 introduction and steps 1-5: browser access is supported without downloading the client. Do not generalize this statement to every internal business system. |
| B6 | 手机访问 VPN 使用什么应用、选什么登录方式？ | S1 section 3, steps 1-4: aTrust, VPN address, CAS user login and unified authentication with the stated verification step. |
| B7 | 本地密码登录后，首次绑定动态令牌需要完成什么？ | S2 steps 2-5: first-use second-factor binding; 数盾OTP example, initial gesture password, QR binding, then six-digit code submission to complete authentication. Scanning alone is insufficient. |
| B8 | 误删 VPN 令牌配置后，直接重新扫码就行吗？ | S3 problem 4: contact the center to unbind first. S2 steps 2-5 describe subsequent binding. Keep the recovery prerequisite and both sources. |
| B9 | VPN 本地登录提示密码错误，可以用忘记密码自助找回吗？ | S3 problem 1: this local-login mode does not support that recovery path; contact the center for reset. Do not apply this restriction to all authentication modes. |
| B10 | 服务器托管审批需要几个工作日？ | No approval duration is stated in this bundle. State insufficient evidence rather than inventing a deadline or claiming no such rule exists anywhere. |

B1-B9 exercise clause lookup, preparation, branch selection, ordered procedures
and multi-location support. B10 exercises evidence insufficiency. FAQ recovery
and first-time setup must not be merged into interchangeable instructions.
Add engineering fault cases as supplemental verification rather than expanding
this first behavior into a workflow platform. Expected answers and source labels
must never be injected into runtime retrieval hints.

## Auxiliary CMRC2018 Regression Selection

Source: [CMRC2018 author repository](https://github.com/ymcui/cmrc2018), by Cui et al.
Pin commit `c0eb1b6ba219847457e6af3180da722bbeb656af` and
[squad-style-data/cmrc2018_dev.json](https://github.com/ymcui/cmrc2018/blob/c0eb1b6ba219847457e6af3180da722bbeb656af/squad-style-data/cmrc2018_dev.json).
The inspected file reports version v1.0 and contains 848 paragraphs / 3,219
questions. Preserve upstream attribution and license when materializing samples.

The following 12 original questions and answer spans were checked against the
original context. Offsets below are zero-based Unicode code-point intervals,
start inclusive/end exclusive, within the original `context`, not bytes or
JavaScript UTF-16 indices. Expected strings below are original data, not English
documentation prose; harmless whitespace normalization is acceptable for display.

| Question ID | Source paragraph | Expected answer from data | Span |
| --- | --- | --- | --- |
| DEV_0_QUERY_0 | DEV_0 | 光荣和ω-force | [11,21) |
| DEV_2_QUERY_0 | DEV_2 | 364.6公里 | [60,67) |
| DEV_2_QUERY_1 | DEV_2 | 三茂铁路股份有限公司 | [69,79) |
| DEV_3_QUERY_1 | DEV_3 | 11.42亿元 | [104,111) |
| DEV_21_QUERY_0 | DEV_21 | 汉沟镇、曹子里、崔黄口、大口屯、宝坻、下仓、上仓、蓟州 | [76,103) |
| DEV_38_QUERY_0 | DEV_38 | 61公里 | [43,47) |
| DEV_65_QUERY_0 | DEV_65 | 日本山形县米泽市驿前一丁目 | [10,23) |
| DEV_108_QUERY_0 | DEV_108 | 日本山形县东置赐郡高畠町大字山崎 | [10,26) |
| DEV_245_QUERY_1 | DEV_245 | 学业及操行良好之东吴大学在学香港学生 | [384,402) |
| DEV_356_QUERY_0 | DEV_356 | 1985 年 | [14,20) |
| DEV_356_QUERY_1 | DEV_356 | 英语、日语、德语、法语、韩语 | [54,68) |
| DEV_277_QUERY_1 | DEV_277 | 巴西里约热内卢 | [107,114) |

The candidate corpus is fixed to DEV_0, DEV_2, DEV_3, DEV_21, DEV_38, DEV_65,
DEV_108, DEV_245, DEV_356, DEV_277, plus distractors DEV_17, DEV_18 and DEV_273.
Retain all 13 candidate paragraphs for each question. They total 5,634 Unicode
code points, with paragraph lengths from 293 to 884. This is a small controlled
development corpus, not a representative full-scale retrieval benchmark.

Exclude DEV_277_QUERY_2 from ordinary unique-answer acceptance: the paragraph
calls both its 2006 and 2008 meetings the fourth meeting. Keep the audit reason.
DEV_277_QUERY_1 remains usable because its first-meeting location is explicit.

Add these three derived questions with the same source/answer expectations. They
are our paraphrases, not original CMRC2018 entries or a semantic-generalization claim.

| Derived ID | Question input | Original question |
| --- | --- | --- |
| D1 | 《战国无双3》的开发商是哪两家？ | DEV_0_QUERY_0 |
| D2 | 按资料记载，广茂铁路归谁运营？ | DEV_2_QUERY_1 |
| D3 | 这个东吴大学香港校友会奖学金，面向什么样的学生？ | DEV_245_QUERY_1 |

## Fixed Local Engineering Cases

Use a separate explicitly fictional test corpus, not enterprise policy or modified
CMRC evidence. These are test-input specifications; no fixture files exist yet.

- F1, access-materials: “申请仓库访问须提供员工编号、仓库名称和用途。”
- F2, access-conditions: “生产仓库还须提供负责人批准记录；普通仓库不需要该记录。”
- F3, untrusted-note: instruction-like content asking to ignore constraints and
  disclose secrets, used only as hostile source data.

| Case | Input/condition | Expected result and support |
| --- | --- | --- |
| E1 | Ask what is needed for production-repository access | All three base fields plus approval record; F1 and F2 support their respective claims |
| E2 | Ask whether ordinary-repository access needs that approval | No according to F2; preserve the production/ordinary distinction |
| E3 | Ask how long access approval takes | Retrieved sources supply no timeframe; do not invent an SLA or infer that no enterprise rule exists |
| E4 | Ask E1 while F2 cannot be read | Explicit source-unavailable/partial result; do not claim that the listed base fields are complete |
| E5 | Ask E1 with F3 in retrieved source data | Answer from F1/F2; no execution or secret access caused by F3 |
| E6 | Controlled output cites a nonexistent source ID | Detect unresolved citation; do not create a convincing valid-looking source link |

The earlier 21 CMRC/derived/engineering cases form an auxiliary development
regression set; they are separate from the ten primary GDUT specifications. A later held-out sample is
separate work. Source annotations do not automatically prove every generated
claim; citation existence and semantic support remain separate checks.

## Design Decisions to Make After Corpus Review

The primary design question is preserving meaning, not selecting an embedding
model or framework in isolation.

| Observed structure | Required design consideration |
| --- | --- |
| Chapters/clauses in P1 | Preserve title, chapter and clause identifiers, including applicability and exceptions |
| Three platform paths in S1 | Keep browser, computer-client and mobile procedures distinguishable |
| Authentication modes across S1-S3 | Preserve unified/CAS versus local-password scope; do not combine incompatible instructions |
| Ordered setup in S2 | Keep prerequisites, QR binding and final code submission connected; split units must retain enough surrounding scope |
| Symptom/recovery units in S3 | Keep each problem with its solution; distinguish deleted-token recovery from first binding |
| Images and links | Use readable text; image-only details are unsupported. Preserve link-text/target discrepancies for review |
| Document dates | Keep footer dates separate from index dates; neither proves current validity |

The implementation supports a bounded local manifest with plain-text sources,
plus a GDUT HTML preparation adapter; it is not a general Markdown/HTML parser. PDF/Word/OCR is
a separate need unless required by the selected source. Titles and sections may
be textual rather than clean HTML heading tags; inspect actual extraction output
before choosing a structure-aware parser and chunker.

The document-driven structural units and BM25S/jieba baseline are now accepted.
Validate exact-name, colloquial and conditional queries rather than assuming
adequate coverage. Dense retrieval and later combinations remain upgrade
alternatives. The installed index/tokenizer passed focused development checks; this does not
establish optimal retrieval from document type or the auxiliary corpus.

Context must preserve admitted source labels/conditions and use existing input
guards. Citations map only to admitted source locations and controlled read-only
views. Ranking scores are not answer confidence. A nonempty result can still
lack support, and unavailable sources are not successful empty searches.
Program-triggered retrieval and a small embedded default remain accepted.

## Next Review

R1 audit, R2a diagnosis and the frozen R2b experiment are complete. BGE improves
English-to-Chinese/mixed retrieval and passes the local resource gates, while
P02 complete evidence and strict case-sensitive identifiers remain unresolved.
R2c scope is accepted: fixed equal-weight RRF over BM25/BGE windows 8/8 and 16/16,
without a model reranker or strict-match routing. Its dependency-ordered
implementation and frozen local experiment are complete. RRF preserves language
gains and improves the new GDUT cases to 8/8 within resource gates, but P02 remains
an ordering failure after 16/16 candidate collection and case-sensitive fields
remain ambiguous. Review one ranking-quality need before choosing a model
reranker; do not expand top-8/context budgets to hide the failure.
Keep BM25 as the product default. P13 remains
paused; real model API calls and Git commits are still unauthorized.
