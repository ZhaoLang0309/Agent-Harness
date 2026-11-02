# R2c Retrieval Evaluation Contract v1

Delivered 2026-10-30 as a focused diagnostic slice. This does not resume the
broader P13 evaluation platform, change production retrieval, run retrieval again,
or evaluate generated answers. No external model API is used.

## Inputs and Relevance Review

`tests/fixtures/rag_eval_contract_v1.json` pins the existing R2c recipe, four saved
reports and a new independent `rag_relevance_v1.json` sidecar. R2b/R2c questions,
mandatory evidence labels and original reports remain unchanged. The evaluator
checks SHA-256 before scoring and checks query labels, evidence provenance,
one-based ranks, duplicate IDs and the selected/admitted partition. Unknown IDs
are input errors, never assumed irrelevant.

There are 68 queries: 59 answerable and nine clarification/unsupported cases.
The source review covers the entire corresponding catalog for each answerable
query: 45 GDUT queries against 33 evidence units and 14 exact-string queries
against 12 units, totaling 1,653 query–evidence judgments. Grades are:

- **2:** directly answers the question or a necessary condition/step it asks for.
- **1:** applicable supporting context, prerequisite, alternative or recovery
  information; sharing the same topic alone is insufficient.
- **0:** reviewed and irrelevant, including wrong platform/entity/condition.
- **Unjudged:** unknown relevance; never silently treated as zero.

The sidecar explicitly declares complete corpus review and a reviewed-zero
default, then stores positive grades and explicit unjudged exceptions. This
compression represents reviewed negatives; absence of an arbitrary label alone
would not justify a negative judgment. Original mandatory evidence remains a
separate reference: an inherited required passage can be supplementary grade 1.

These are **assistant-authored, source-reviewed, post-hoc and unblinded labels**,
not authoritative independent gold. Learner review is pending. The rubric and
labels were fixed before computing these precision/nDCG scores, but after R2c
outcomes were observed. Original validation cases are now observed same-corpus
diagnostics, not untouched holdout data. Future rubric changes require a new
sidecar/contract version, preserving v1.

## Stages and Metrics

Each configuration scores each query once at three boundaries:

1. **Candidate union:** all saved route candidates; treated as unordered.
2. **Fused top-8:** first eight saved ranked candidates (possibly fewer).
3. **Admitted context:** evidence actually packed into the request, in packer order.

For a stage, let `P` be its unique returned IDs, `R` all grade 1/2 IDs in that
query's full catalog, and `M` its original mandatory IDs.

| Metric | Exact meaning | Implementation |
| --- | --- | --- |
| ID Context Precision | `len(P & R) / len(P)`; actual returned count, without padding to eight | Ragas `IDBasedContextPrecision` |
| Relevant-ID Recall | `len(P & R) / len(R)` | Ragas `IDBasedContextRecall` |
| Required-ID Recall | `len(P & M) / len(M)` | Ragas `IDBasedContextRecall` |
| Required Complete | 1 iff every mandatory ID is present | Local deterministic check |
| nDCG@8 | gain `2**grade - 1`, discount `log2(rank + 1)`, ideal top eight from the entire judged catalog | Local standard graded nDCG |
| Required MRR@8 | reciprocal rank of the first mandatory ID, or zero if absent | Local ranking metric |

The two ID metrics call **real Ragas 0.4.3**, with `SingleTurnSample` containing
IDs only. They are not an LLM judge or text-similarity substitute. ID precision
is order-insensitive and is **not** Ragas's AP-style LLM Context Precision.
Required MRR can be perfect while another mandatory passage is missing; Complete
therefore remains essential. nDCG captures ordering with graded relevance.

Rules for undefined and incomplete observations:

- Empty predictions: precision is N/A; answerable recall, completeness and
  ordered nDCG/MRR are zero. Ragas's undefined NaN becomes JSON `null` with a
  reason, never a silently perfect score. Infinite/unexpected nonfinite scores
  are rejected.
- Clarification/unsupported cases have no relevance reference: all six metrics
  are N/A. Their retrieval output does not demonstrate correct refusal.
- A returned unjudged ID makes precision N/A. Any unjudged catalog ID makes
  relevant recall/nDCG N/A. Required recall can still be calculated from its
  unchanged complete mandatory reference.
- Candidate union has no nDCG/MRR: its saved fused order is not used to invent
  ranking quality for an unordered pool.

Aggregation is unweighted **per-query macro**, over numeric values only, with
total/answerable-eligible/numeric counts and N/A reasons for every metric.
Reports include empty-answerable counts, actual return-count distributions and
split/kind strata. Three timing rounds are not three independent relevance
samples. Related intent families remain identified; no significance or broad
generalization claim is made from these small, related groups.

## Executed Results

Re-scored the four existing R2c reports without indexing, query encoding, answer
generation or new resource timing. Top-8 results (59 eligible of 68 queries):

| Configuration | ID precision (numeric n) | Relevant recall | Required recall | Required complete | nDCG@8 | Required MRR@8 |
| --- | --- | --- | --- | --- | --- | --- |
| BM25 | 0.2425 (51) | 0.7613 | 0.8136 | 0.8136 | 0.6917 | 0.6819 |
| BGE-M3 | 0.1949 (59) | 0.9562 | 0.9831 | 0.9661 | 0.9051 | 0.8862 |
| RRF 8/8 | 0.1992 (59) | 0.9647 | 0.9831 | 0.9831 | 0.8804 | 0.8581 |
| RRF 16/16 | 0.1886 (59) | 0.9308 | 0.9831 | 0.9831 | 0.8771 | 0.8607 |

Recall, completeness, nDCG and MRR have 59 numeric cases per configuration.
BM25 has eight empty answerable results, excluded only from undefined precision;
their zero recall/ranking scores remain included. Therefore its higher
conditional precision must not be interpreted as an unconditional win over
dense/hybrid. Precision also depends on return count: retrieving eight passages
for a one-passage question naturally yields a low value even with perfect recall.

Candidate-union relevant recall is 0.7613 / 0.9562 / 0.9703 / **1.0000** in
the same order. RRF 16/16 finds every positively judged passage, then loses some
before top-8 (0.9308): the observed bottleneck is fusion/selection, not candidate
recall. The wider pool's precision is 0.0974; union precision is diagnostic of
candidate noise, not directly comparable with a fixed top-8 output.

Dense ranks relevant passages better overall than either hybrid by nDCG, while
hybrid improves mandatory complete coverage. These are distinct objectives;
better candidate coverage alone does not establish better ordering or answers.
Top-8 and admitted-context scores are identical in this run: no observed budget
loss, without claiming budgets can never cause loss. These measurements support
reviewing ranking quality before expanding context or selecting a reranker.

Per-query, split/kind, three-stage scores and historical resource observations
are in `.local-knowledge/r2c-ragas-v1.json` (Git ignored). Original p95/RSS are
explicitly historical, not measurements of this scoring command. No product
default is promoted. Answer correctness, citation entailment, faithfulness,
refusal quality and corpus freshness are not evaluated by these ID metrics.

## Reproduction and Dependency Boundary

Base tests and input validation do not require Ragas:

```bash
.venv/bin/python -m unittest discover -s tests
.venv/bin/python examples/rescore_retrieval.py --validate-only
```

Use an isolated environment for the actual library, separate from runtime
extras. The lock records the tested Python 3.13/macOS arm64 dependency versions;
regenerate and validate on another platform rather than assuming portability.

```bash
uv venv .local-knowledge/ragas-env --python 3.13
uv pip install --python .local-knowledge/ragas-env/bin/python -r examples/requirements-ragas.lock
.local-knowledge/ragas-env/bin/python tests/ragas_integration.py
.local-knowledge/ragas-env/bin/python examples/rescore_retrieval.py
```

Installing packages needs network access; evaluation does not. The dedicated
entry points disable Ragas telemetry and install a process audit hook rejecting
network connections, DNS resolution and datagram sends before importing Ragas.
Only the two ID metric objects are constructed; no LLM/embedding factory or
`ragas.evaluate()` defaults are invoked.

Ragas 0.4.3 has an unconstrained LangChain dependency and imports a VertexAI
adapter removed in Community 0.4.2. `langchain-community==0.3.31` preserves that
interface; the resolved 97-package isolated environment passes `uv pip check`
and the actual metric tests. This dependency burden is why Ragas is not a
Harness runtime requirement. The public ID imports emit deprecation warnings:
0.4.3's suggested collections namespace does not actually export the ID
classes. The isolated adapter deliberately pins the working API; a future
upgrade needs API and score-equivalence checks, not a blind import replacement.

The evaluator requires the exact saved reports pinned by the contract. It
refuses to overwrite an existing output; use `--output` with a new filename for
reproduction. A newly executed retrieval experiment will generally have new
timing/report hashes and needs its own versioned contract. No report is
silently accepted by changing v1 hashes. Output includes code/input hashes and
the pending-review limitation. Local source pages, model files and raw experiment
reports are not redistributed by the source package.

Verification: 777 base offline tests and three actual Ragas integration tests
pass. Base tests cover explicit judgment scope, required/relevant separation,
graded ranking, empty/unjudged cases, macro denominators, malformed observations,
hash rejection and atomic no-overwrite output. The source-rebuilt installed
distribution is checked separately from the optional Ragas environment.

Sources: [Ragas ID Context Precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/),
[Ragas ID Context Recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/),
[pinned precision implementation](https://github.com/vibrantlabsai/ragas/blob/v0.4.3/src/ragas/metrics/_context_precision.py),
[pinned recall implementation](https://github.com/vibrantlabsai/ragas/blob/v0.4.3/src/ragas/metrics/_context_recall.py).
