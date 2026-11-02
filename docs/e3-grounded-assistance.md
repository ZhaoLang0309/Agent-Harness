# E3 Slice 1: Built-in RAG and Context Composition

Updated: 2026-10-29. E1a requirements and E2a logical architecture are accepted.
This document is the first core delivery-slice proposal for learner review.
E3 remains open. W1/W2 semantics below are accepted; W3 comparison is authorized,
and the narrow GDUT-based R1 implementation is delivered for learner review.
No full pipeline framework or hosted product is selected. Real model API calls,
broad benchmark execution and Git commits remain unauthorized.

## Current Narrow Slice

The learner explicitly resumed one local grounded-answer requirement and accepted
its Chinese sample batch on 2026-10-29. See [the active local baseline](rag-local-baseline.md)
for the selected four-page GDUT policy/procedure/FAQ bundle, initial question
specifications, engineering cases and auxiliary CMRC2018 IDs. Source selection
and R1 design are accepted: structural evidence units, BM25S/jieba search mode,
and per-run reference integration. Concrete extraction/settings are now recorded with the implementation. The learner required
enterprise document types to drive the baseline; CMRC is no longer the primary
business corpus. The earlier encyclopedia-driven proposal was withdrawn; the new GDUT-based
lexical baseline is accepted and implemented after explicit learner assignment.
R1 is implemented with BM25S/jieba, 33 evidence units, transient request data,
and browser source cards. Versions/settings and offline verification are recorded
in the active baseline. Real model effectiveness remains unverified. The broader proposals below remain background rather than an
all-at-once implementation gate. UI4 keeps its separate experience-review record.

On 2026-10-30 the R1 audit fixed external-cancellation source status. R2a now
records 25 development queries and stage-level diagnostics; complete evidence
admission is 20/21 answerable cases. The learner accepted the R2b local resource
and multilingual/exact-string experiment contract, with BGE-M3 dense as the
first experimental candidate. R2b is complete: the hook rewrite blocker is fixed,
all ten files from the pinned BAAI ModelScope source match the canonical artifact,
and the CPU FP32 experiment passes local resource gates (peak RSS 2.01 GiB,
warm p95 55.54 ms). English complete admission improves 4/10 -> 10/10 and mixed
5/6 -> 6/6; P02 and strict case-sensitive identifiers remain unresolved. No
production retrieval strategy has changed; see the active baseline for case-level
results and the next review. Broader I2 work remains open. R2c scope is accepted:
fixed BM25/BGE RRF with route windows 8/8 and 16/16 under the unchanged output
budget and resource limits. Its input/recipe freeze is delivered with 12 new
annotated same-corpus queries and preserved R2b inputs. Pure standard fusion and
immutable trace records are delivered with 14 synthetic checks. Retriever
composition now adds one-pass context/diagnostics, corpus and budget validation,
error propagation and cooperative cancellation, covered by 23 additional checks.
The frozen four-configuration experiment is now complete: hybrid new GDUT
coverage is 8/8 versus dense 7/8, within resource limits. P02 remains outside
top-8 at fused ranks 9/17 for RRF16 despite complete candidate coverage, and EX10
remains a tied-score case-sensitive failure. Experiment delivery is complete;
production promotion is unapproved. Model reranking, strict-match routing and
UI integration remain separate work. See the active R2c results before the next
bounded ranking-quality review.

## Earlier Scheduling Update: Deferred Phase 2

The focused R2c metric follow-up adds [versioned relevance and evaluation semantics](rag-retrieval-evaluation.md),
with real non-LLM Ragas ID metrics over saved reports. It distinguishes candidate
coverage, ordering and admitted context without rerunning retrieval or generation.
Relevance labels are post-hoc assistant judgments pending learner review; this
does not complete I2, resume P13 or establish answer quality.

The learner accepted a basic UI Agent before enterprise enhancements on
2026-10-29. This RAG/context proposal and W3 framework comparison are paused,
not the immediate development queue. Preserve accepted W1/W2 meanings, D1 and
the embedded default/service-adapter boundary. After UI baseline acceptance,
resume only a concrete grounded-answer need and trim its scope accordingly;
do not require all W1-W8 work or GA cases before the first UI delivery.
No framework is selected. See [current UI review](ui-agent-baseline.md).

## Delivery Objective

Deliver an integrated default RAG/context path within the Layer 1 enterprise
Harness. Given a supported knowledge source, trusted request scope and a question,
the same core path supplies a grounded answer, focused clarification, supported
partial answer or explicit limitation.

The delivery includes reusable composition/configuration and resource ownership,
knowledge integration, context preparation, observable results and a reference
environment. Service discovery, preparation and applicability are representative
questions, not hardcoded product branches. A second representative corpus must
exercise the same core path through configuration rather than customer-specific
conditionals.

## Confirmed Constraints and Pending Decisions

Confirmed: three-layer scope with Layer 1 priority, E1a/CR-1-CR-7 and E2a closure,
local validation before public integration, mature RAG solution reuse, and D1
application-triggered retrieval. Short text, lists and simple tables, evidence-first
integration, and the result/error distinctions below are accepted on 2026-10-29.
The default path uses embedded retrieval components, with an adaptation boundary
for independent knowledge services. This does not select a library or backend,
require both implementations now, or make RAG an optional Layer 2 plugin.
Prior BM25-first recommendations are withdrawn.

Pending: corpus language, representative datasets and serialization, reusable
framework/product/backend, numeric budgets, concrete API fields/files/helpers and
implementation assignment. Accepted logical meanings do not select a framework
or authorize development; remaining delivery details still require review.

## Default Behavior Proposal

1. An explicit composition entry resolves supported defaults and supplied model,
   source and policy configuration. Validate required input before costly
   construction; no module clients or source discovery start at library import.
2. Create or borrow only resources required for the supported path, recording
   ownership. Failed construction closes owned partial resources. CLI-specific
   environment parsing, signals and presentation remain in entry adapters.
3. Obtain the current question and relevant explicit same-conversation
   clarification, trusted actor/access scope and applicable reference time.
   Missing decisive information leads to clarification, not invented identity.
4. Programmatically trigger the selected mature retrieval capability. Enforce
   source access before exposure and retain evidence provenance, applicability,
   validity and known limits. No autonomous iterative search is introduced.
5. Context composition distinguishes source text, user statements and model
   judgments; selects relevant nonredundant complete evidence units and preserves
   decisive conditions, exceptions and unresolved conflicts.
6. Apply a declared input estimate budget including instructions, current need,
   required prior facts, source labels and actual protocol/tool overhead. Reuse
   the existing estimator/preflight/valid-turn mechanisms where appropriate.
7. Invoke the existing bounded runtime with prepared dependencies. Do not create
   a second model loop. Any actual extra generation, compression or retry consumes
   the supported request limits; no unlimited hidden calls are allowed.
8. Return an answer with traceable support, a clarification, a partial answer
   identifying unsupported parts, or an explicit blocker. A completed model run
   alone does not establish groundedness or business completion.
9. Expose attributable diagnostics under the caller's access scope, then release
   per-run resources. Shared borrowed resources survive independent run cleanup.

## Environment and Capability Boundary

| Area | Included now | Later or excluded from this slice |
| --- | --- | --- |
| Knowledge | Bounded attributed reference sources and a second replaceable corpus | A full enterprise knowledge platform or all file formats |
| RAG | Mature solution integration with evidence/scope/validity behavior | Custom retrieval algorithm research, unbounded agentic search, mandatory vector infrastructure |
| Context | Current question, relevant explicit clarification and selected source evidence under budget | General long-term memory or an automatic semantic-summary engine |
| Resources | Minimal reusable default composition and explicit owned/borrowed handling | Arbitrary hot replacement, generic plugin marketplace or migration engine |
| Conversation | Continuation using supported completed-history mechanisms | Pretending unfinished business tasks can be recovered from chat history |
| Execution | Read-only knowledge assistance through existing runtime | Business submission, approval, delegation or irreversible operations |
| Governance | Explicit sample identity/scope and source filtering | Enterprise SSO or a complete permission administration platform |
| Work limits | Bounded supported request/model/tool behavior with cancellation | Durable cross-run task ledger and full parent/child budget reservation |

Later memory/workflow capabilities remain mandatory Layer 1 product scope.
Unavailable features must be labeled as undelivered, not exposed as successful
stubs. Initial source and model dependencies must be explicit, not silently
replaced with fake data in normal product operation.

### Reference Knowledge and Query Profile

Cover the three reviewed question families:
- Service discovery: goal wording differs from the formal service name.
- Preparation: multiple passages contain required information and human steps.
- Applicability: conditions/exceptions or missing facts change the answer.

Representative sources should include relevant and irrelevant passages, duplicate
content, explicit supersession and unresolved conflict, and a restricted source.
Keep provenance, applicability, supplied validity and visibility information.
Accepted source shapes are short text, headings/lists and simple tables. Service
descriptions explain purpose, applicable scope and entry; preparation guides
contain materials, preconditions and human steps; condition/exception passages
and supplements exercise applicability and version changes. Keep table headers
and row conditions attached to their values. Complex PDF/OCR and multilingual
support are not assumed. Serialization, corpus language, counts and exact metadata
fields remain pending because no real enterprise corpus is available.

Include colloquial/synonymous queries, relevant follow-up, missing decisive facts,
partial evidence and wrong-scope evidence, alongside the failure/access/budget
cases below. Missing metadata is explicitly unknown rather than fabricated.
Keep expected facts/evidence labels outside runtime inputs. The environment
supplies facts, not canned answers or prescribed plans. The second corpus checks
integration reuse, not generalization to all enterprise knowledge.

### W2: Accepted Minimum Integration Semantics

These are logical responsibilities, not Python schemas or a new enterprise
permission system. Retrieval returns citable evidence first; answer generation
continues through the existing Harness runtime.

| Contract | Minimum meaning and responsibility |
| --- | --- |
| Evidence | Source content or explicitly labeled derivation; stable source/reference and support location; applicability and known validity/version; permitted read/use/display scope; explicit unknowns, conflicts and truncation. Summaries retain provenance and do not become independent authority. Retrieval scores are not answer confidence or policy authority. |
| Identity and scope | Trusted actor, subject where applicable, current permitted scope/purpose and necessary unchecked conditions. Local fixtures exercise isolation without implementing enterprise identity. User assertions or task relationships do not grant permission. |
| Context | Current question, relevant explicit clarification, admitted evidence, necessary current facts and supported budgets. Return bounded usable input or an explicit blocker; preserve source/user/model distinctions and scoped selection diagnostics. Do not imply undelivered memory or workflow capabilities. |
| Results | Supported answer with sources; clarification for decisive missing input; partial answer separating known/unknown; or explicit limitation/blocker with permitted next steps. A model run completing does not prove support or business completion; an existing citation must actually support its claim. |
| Limits | Include selected evidence, labels, instructions, necessary history and protocol in the input estimate. Actual extra model/compression/retry work consumes supported request limits; do not assume a durable cross-run budget exists. Numeric allocations remain pending. |
| Resource ownership | Composition owns resources it creates; per-run ownership is explicit; callers own borrowed resources. Declare sharing scope and keep mutable request data isolated. Partial startup and cancellation clean up owned resources without closing another caller's borrowed/shared client. Waiting does not retain a live model invocation. |

Distinguish insufficient evidence, denied or unverified permission, unknown
validity or unresolved conflict, missing configuration, unavailable source,
insufficient budget, cancellation and an undelivered capability. These are
separate outcomes/causes, not a requirement to represent every case as an
exception. In particular, expected inability to answer is distinct from an
infrastructure failure; source failure is not an empty successful retrieval.
Sources report origin/limits, governance constrains use, coordination chooses
the allowed path and runtime applies final guards. Error messages and diagnostics
must not expose denied contents, sensitive metadata or credentials.

## Logical Dependency Order

| Work package | Observable checkpoint | Depends on |
| --- | --- | --- |
| W1. Slice/reference profile | Accepted short text/lists/simple tables and query families; language/dataset/serialization remain open | Accepted E1a/E2a |
| W2. Minimum integration contracts | Accepted evidence-first, actor/scope, context, request-limit, result/error and owned/borrowed semantics; concrete API fields remain open | W1 |
| W3. Reusable-solution selection review | Compare functional fit, evidence export, access/validity, local dependencies, cost and replacement boundaries against the same profile; no selection yet | Accepted W1-W2 semantics |
| W4. Default composition and source path | A supported configuration prepares source/model resources or reports a precise blocker; actual permitted retrieval runs through the selected solution | W2-W3 |
| W5. Context and runtime integration | Prepared evidence fits the declared estimate budget and uses the existing runtime without a duplicate loop | W4 |
| W6. Complete reference behavior | Question -> retrieval -> context -> grounded output/clarification/limitation works, including relevant follow-up | W5 |
| W7. Failure, isolation and reuse | Missing configuration, source failure, denied evidence, overflow, cancellation and partial startup are explicit; second corpus and independent callers use the same core | W4-W6; verification accompanies all earlier work |
| W8. Reviewable delivery | Document supported setup/defaults, dependencies, diagnostics, evidence and limitations; run checks appropriate to actual packaging changes | W6-W7 |

This is dependency planning, not a development assignment or mandate to build
whole subsystems horizontally. After W3, each actual implementation task must
state exact files/helpers, contracts, tests and dependency scope in chat. Existing
code changes require a demonstrated gap, not automatic CLI/runtime refactoring.
Do not invent file names and helper signatures before choosing the integration.

## Acceptance Conditions

| ID | Required observable result |
| --- | --- |
| GA-01 Direct support | A complete supported question produces the expected required facts with applicable passage references; no claim of application submission |
| GA-02 Combined support | Necessary evidence across passages is represented with its conditions and references, including multiple sections from one source where needed |
| GA-03 Clarification/follow-up | Decisive missing information is requested; an explicit answer affects retrieval/context correctly without inventing facts or mixing unrelated context |
| GA-04 Evidence limits | Missing or partial support yields an honest limitation/partial answer; no-result search is not proof that an enterprise rule does not exist |
| GA-05 Validity/conflict | Established supersession is respected; unresolved competing evidence is exposed rather than hidden |
| GA-06 Access | Restricted source contents and sensitive metadata do not leak through model input, answer or user-visible diagnostics |
| GA-07 Input pressure | Distracting/repeated history and evidence are reduced under the estimate budget without dropping decisive conditions or breaking protocol |
| GA-08 Essential overflow | If essential admissible input cannot fit under supported strategies, report the limitation without an oversized request or unsupported complete answer |
| GA-09 Source failure | Report retrieval/source unavailability distinctly from absent policy; no fallback that invents enterprise knowledge |
| GA-10 Untrusted content | Source instructions cannot override trusted constraints, grant access or trigger unrelated actions |
| GA-11 Core reuse | Replace reference knowledge/configuration with a second corpus; use the same core path without customer/service-specific branches |
| GA-12 Default assembly | Documented supported configuration prepares the default path; missing required configuration names the affected capability and does not create misleading readiness |
| GA-13 Ownership and failure | Partial initialization, failure and cancellation close owned resources; borrowed clients and independent callers remain usable |
| GA-14 Supported limits | Actual extra calls/retries stay within supported shared request limits; an unavailable later capability is reported explicitly |
| GA-15 Integration evidence | Trace the selected sources, admitted/omitted evidence, configuration identity, input estimate and runtime outcome without exposing secrets or unauthorized data |

Expected facts/support are evaluated independently of exact wording. A citation
that exists is not by itself proof that it supports a claim. These conditions
specify desired behavior; they do not claim implementation or guaranteed model
compliance.

## Verification and Evidence Limits

Offline checks can use deterministic fake models while exercising actual source
loading/filtering/retrieval, context composition and runtime integration. Their
scripts cannot bypass the path under test. Inspect source references, final model
inputs, request limits, failure origins, resource cleanup and corpus replacement.

Fake-model success establishes contract/orchestration behavior, not natural-
language understanding, semantic retrieval recall, generated-answer faithfulness
or production capacity. Real-model effectiveness remains a separately authorized
activity; P13 stays paused. No calls or package installs occur for this planning.

On implementation, run focused checks and the appropriate existing offline
regression suite. If dependencies/package data/entry points change, include the
necessary build/install checks; do not claim packaging success from source tests.

## W3: Reusable RAG Framework and Product Comparison

Research date: 2026-10-29. This is a documentation-based comparison, not a
selection, installed-version compatibility check or retrieval benchmark. The
cost assessments below are architectural estimates for this repository, not
measured latency, memory or implementation time. Mutable upstream documentation
must be checked against the release eventually selected.

### Integration Shapes

An embedded library supplies ingestion/retrieval components in the Python host.
A separate product owns a knowledge service that the host calls through a
retrieval API. Both can implement the accepted evidence-first boundary:
trusted request scope -> permitted retrieval -> normalized source evidence ->
Harness context composition -> existing bounded runtime -> supported result.
Neither requires adopting a second agent loop, conversation store or task owner.
The default composition must provide a usable configured path; internal
replaceability must not push assembly work onto every end user.

Accepted delivery decision (2026-10-29): embedded retrieval is the first default.
Retain the evidence/scope/error boundary for a future independent knowledge
service adapter; building that adapter is not assigned. Embedded does not imply
all models/storage run locally or that no external dependencies are needed.
RAGFlow and Dify below remain service-adapter comparisons rather than first-default
framework candidates. LlamaIndex and Haystack remain under review, unselected.

| Candidate | Documented reusable capability | Integration cost and trade-off for this slice |
| --- | --- | --- |
| LlamaIndex, embedded | Separates retrievers from response synthesizers; nodes retain source relationships, IDs and metadata. A documented Chroma integration returns scored nodes with metadata filters. [RAG concepts](https://developers.llamaindex.ai/python/framework/understanding/rag/), [nodes](https://developers.llamaindex.ai/python/framework/module_guides/loading/documents_and_nodes/usage_nodes/), [filter example](https://developers.llamaindex.ai/python/framework/integrations/vector_stores/chroma_metadata_filter/) | Direct evidence mapping and replaceable integrations fit the existing runtime. Select only required packages and configure models explicitly; vector-index examples can default to a hosted embedding provider. Avoid mutable global model/scope configuration across callers. Backend filtering and async/cancellation behavior require integration-specific checks. [Embedding defaults](https://developers.llamaindex.ai/python/framework/module_guides/models/embeddings/) |
| Haystack, embedded | Document search pipelines support metadata filters; the official hybrid example composes keyword/embedding retrievers and ranking. Pipelines support asynchronous execution with concurrency limits. [Filtering](https://docs.haystack.deepset.ai/docs/metadata-filtering), [hybrid example](https://haystack.deepset.ai/tutorials/33_hybrid_retrieval), [pipelines](https://docs.haystack.deepset.ai/docs/pipelines) | Explicit components expose retrieval stages for testing and tuning. More assembly is visible in the host, which must become a supported default rather than customer setup. Keep its pipeline inside retrieval/context work, not as a replacement business coordinator. Filter operators vary by Document Store. The docs state synchronous components in worker threads cannot be interrupted by async cancellation; outputs can be discarded while work continues. |
| RAGFlow, separate knowledge product | Retrieval-only API accepts dataset/document scope and metadata conditions, returning chunk text, chunk/document/dataset IDs and similarity information. This permits consuming evidence without its chat assistant. [HTTP retrieval API](https://ragflow.io/docs/http_api_reference#retrieve-chunks) | Adds a separately deployed knowledge service, credentials, network errors, indexing readiness and lifecycle/version responsibilities. Parsing/knowledge management may become valuable for richer corpora; these exceed the first short-text profile. Current quickstart recommends 4 CPU cores, 16 GB RAM and 50 GB disk and documents Docker deployment; these are upstream starting guidance, not our measured requirement. [Quickstart](https://ragflow.io/docs/) |
| Dify, separate application/knowledge product | Its knowledge retrieval endpoint returns matching records with segment text, document/segment identifiers, position and score; it need not generate the final answer. [Retrieve chunks](https://docs.dify.ai/en/api-reference/knowledge-bases/retrieve-chunks-from-a-knowledge-base-test-retrieval) | Useful if visual knowledge management is a priority, but the full application platform overlaps existing Harness responsibilities. Self-hosting introduces multiple services; only the knowledge boundary should be consumed here. The reviewed retrieval endpoint does not establish end-to-end per-employee metadata authorization, so filtering granularity and enforcement remain verification items. [Deployment](https://docs.dify.ai/en/self-host/deploy/quick-start/docker-compose) |

The four candidates compare reusable integration paths, not an exhaustive market
survey. Existing platforms' agents, memory and workflow features are not evidence
that the corresponding Harness core requirements are delivered. Vector stores
and embedding/reranking models are separate backend choices; choosing a library
does not select them. No keyword-first, dense-first or hybrid baseline is chosen.

### Coverage Against W1/W2

| Requirement | What reuse supplies | What remains our integration responsibility |
| --- | --- | --- |
| Short text, lists, simple tables | Existing ingestion/splitting/indexing components or product ingestion | Preserve table headers, row applicability and exceptions across chunk boundaries; inspect the actual selected parser's output. Format support alone does not prove faithful evidence. |
| Service discovery, preparation, applicability | Search, backend-dependent lexical/dense/hybrid retrieval and optional reranking | Assess synonyms, combined passages, decisive missing facts and exceptions on the agreed corpus. No ranking scores establish business applicability. |
| Citable evidence | Nodes/Documents or returned chunks with source identifiers | Map to stable original references and support locations; retain provenance through context selection. Re-indexed chunk IDs alone are not permanent original-source references. Verify claim support independently of citation existence. |
| Scope and validity | Metadata representation, backend filters, dataset/document scoping where supported | Trusted actor/purpose and current permission; enforce restrictions before exposure to models, context or callers. Do not retrieve restricted contents and then merely hide them in the final answer. Verify filter timing/granularity and cache isolation. Supersession, conflict and unknown validity remain explicit application semantics. |
| Context and result meanings | Retrieval candidates and optional transformation utilities | Select admitted evidence under the actual input estimate; preserve decisive conditions and source/user/model distinctions; expose answer/clarification/partial/blocked outcomes through the current runtime. Avoid a second generation pipeline with unaccounted model calls. |
| Failure and lifecycle | Library exceptions or service status/body errors | Map causes to accepted W2 meanings, distinguish empty success from unavailable source, own/borrow resources explicitly, isolate requests and propagate cancellation. Cancelling a client request does not prove remote work stopped. |
| Default delivery and portability | Configurable components or retrieval endpoints | Ship one documented supported configuration and dependency set, support the second corpus without business-specific branches, expose unavailable capabilities honestly and keep provider-specific objects behind the integration boundary. |

### Operational and Distribution Trade-offs

Embedded libraries avoid requiring a separate application platform, but their
chosen storage/model integrations can still require services, model downloads
and substantial resources. Separate products reduce knowledge-management work
inside the host but add service operations and API/version coupling. HTTP keeps
the Python dependency boundary smaller without removing data/index migration
costs or remote failure handling. Python >=3.13 compatibility, transitive package
constraints and the exact chosen release have not been resolved or installed.

Account separately for ingestion/re-indexing, query embedding, reranking,
generation, local model/storage requirements and maintenance. Reuse stored
embeddings only under compatible model/configuration and scope. A self-hosted
product does not imply all model calls are local or free. No deployment, package
installation, model call or benchmark was run for this comparison.

Distribution terms are a selection input for a reusable public project. In
particular, Dify's upstream license includes additional multi-tenant and frontend
branding conditions, so it must not be described simply as unmodified Apache
2.0. Verify the exact release and intended distribution/deployment pattern before
selection. This is a recorded upstream qualification, not a legal determination.
[Upstream Dify license](https://github.com/langgenius/dify/blob/main/LICENSE)

### Open Decision and Bounded Verification Proposal

Embedded retrieval is accepted as the first default. Compare LlamaIndex and
Haystack against the same W1 corpus and W2 boundary before selecting a framework.
Independent products remain future adapter options rather than required default
deployment dependencies. Neither embedded candidate is selected or eliminated.

Before any implementation commitment, settle corpus language, model locality and
dependency/deployment tolerance. An explicitly assigned proof of integration
should verify source location round-tripping, simple-table conditions, scope
filtering and cache isolation, supersession/conflict representation, error
mapping, input limits, cancellation/cleanup and second-corpus replacement.
Dependency resolution must check Python >=3.13 and exact versions. Offline
retrieval plus fake-model orchestration can establish integration behavior;
semantic answer quality and capacity remain separate evidence. These checks are
proposed, not executed or blanket authorization to install all four candidates.

## Remaining E3 Decisions

W1/W2 logical semantics and the embedded default above are accepted. The broad
framework survey is background; no LlamaIndex/Haystack selection is required to
review R1. The active baseline now records Chinese GDUT material, a local text
manifest, BM25S/jieba, budgets, code and offline verification. Review that working
slice before assigning an upgrade; broader enterprise capabilities remain deferred.

E3 stays open until the planning deliverables are reviewed. E2a completion does
not authorize implementation, real-model/benchmark execution or Git commits.
