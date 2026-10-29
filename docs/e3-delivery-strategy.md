# E3 Delivery Strategy: Capabilities and Validation Environments

Scheduling update, 2026-10-29: deliver the [basic UI Agent](ui-agent-baseline.md)
first, then one enterprise enhancement at a time. The environment and RAG
progression below is retained Phase 2 background, not the current next task.
Public-environment integration, framework selection and P13 remain deferred.

Product-scope update, 2026-10-28: [the three-layer Harness direction](enterprise-harness.md)
now governs this strategy. RAG, context, memory and workflow are integrated Layer 1
core deliverables; Layer 2 plugins add specific functional/business behavior.
Local-first/public-later remains accepted. Earlier progression below is reference
material refined by the core-delivery stages in the product supplement. E1a core
requirements and CR-1 through CR-7 are accepted; E2a logical closure was accepted
on 2026-10-29. E3 previously refined default RAG/context behavior; that work is now paused
behind UI baseline acceptance.

Status: environment route accepted on 2026-10-28; E3 remains open for slice-level
requirements/design and task breakdown. The learner selected local validation
first, later public-environment integration, and grounded assistance as the first
slice to refine. No package installation, benchmark
run, model API call, or business code is authorized by this document.

## Direction and Decision Status

The accepted training principle is simple-to-complex progression with reusable
capabilities. Earlier A resource access, B collaborative repair, and C composite
preparation examples illustrate increasing complexity; they no longer define a
required enterprise-platform implementation sequence. A may remain a reference
case rather than become the abstraction that all capabilities must fit.

The accepted route is to build capability-driven, end-to-end behaviors in a
small local validation environment, then adapt to a public environment for an
independent portability check. The [grounded-assistance review](e3-grounded-assistance.md)
retains the deferred first knowledge slice; its detailed boundaries, design choices and
acceptance cases remain proposals for learner decisions. No new framework, database, protocol, or business
platform is selected. The environment supplies evidence and operations; the
Harness core remains responsible for its integrated reasoning, context, memory,
and continuing task capabilities. A plugin supplies specialization rather than
rebuilding that stack.

## Public Environment Evidence

Verified against official project documentation on 2026-10-28:

| Resource | Documented provision | Integration implications and limits |
| --- | --- | --- |
| [tau-bench family: domains](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/domains/README.md) | Policies, tasks, simulated data and tools; includes a knowledge-retrieval domain | Choose a domain and release. Existing customer-service domains do not all exercise retrieval in the same way |
| [tau-bench agent integration](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/agent/README.md) | Custom agent receives tools/policy and implements message/state methods | Adapt message formats, tool dispatch, errors and lifecycle to the Harness; the environment does not replace application case ownership |
| [tau-bench retrieval](https://github.com/sierra-research/tau2-bench/blob/main/src/tau2/knowledge/README.md) | Configurable retrieval, including BM25 and embedding/shell variants | BM25 retrieval can avoid embedding API/sandbox dependencies. This does not make an entire agent/user-simulator evaluation model-free; default configurations must be reviewed |
| [AppWorld](https://github.com/StonyBrookNLP/appworld) | Executable simulated apps, APIs, tasks, task worlds, and evaluation; API/MCP serving is documented | Install environment and data; map execution and result semantics. Rich task worlds aid multi-step tool practice, but do not inherently test durable cross-session assistant memory |
| [WorkArena](https://github.com/ServiceNow/WorkArena) | Browser tasks on ServiceNow, including compositional work | Requires instance access and browser integration; adds interaction complexity unrelated to the current API-oriented learning focus |
| [LongMemEval](https://github.com/xiaowu0162/LongMemEval) | Timestamped multi-session histories, questions, evidence and memory ability categories | Useful memory data rather than a mutable business workflow environment |
| [CRAG](https://github.com/facebookresearch/CRAG) | Factual QA data and mock web/knowledge-graph search APIs | Useful retrieval evidence rather than submission, handoff, or durable workflow state |

These are public documented mechanisms, not results reproduced in this repository.
Costs and suitability below are design judgments. No current upstream dependency
compatibility with this repository is claimed. Pin versions, data and configuration
before any later authorized adapter or evaluation assignment.

## Capability Coverage Comparison

Coverage means suitability for exercising a capability, not built-in implementation
of that capability for our assistant.

| Capability | tau-bench family | AppWorld | Small local environment |
| --- | --- | --- | --- |
| RAG | Knowledge domain offers direct retrieval practice; other domains may simply supply policy text | Good for API discovery and querying app data; curated document retrieval requires separate design | Control corpus, relevant evidence, distractors, missing answers, source changes and access scope; content diversity must be supplied |
| Context management | Multi-turn interaction and tool responses exercise context selection; budget/compression behavior remains our responsibility | Tool documentation, observations and multi-step tasks create context-selection pressure | Control long tool outputs and irrelevant history to inspect what is included or omitted; artificial workloads may be too easy |
| Cross-session memory | Agent state across turns is documented; do not infer a durable multi-session memory benchmark from it | State within a task world is useful, but not evidence of cross-session assistant memory | Explicitly test new conversation/run boundaries, relevant reuse, corrections, expiry and employee isolation; avoid memorizing expected answers |
| Workflow coordination | Policy-constrained action sequences and mutable state support tool/task practice; application waits, resume and acceptance may need extensions | Strong API composition and observable side effects; long-lived business case semantics remain an application concern | Inject waits, external updates, unknown outcomes, checker unavailability and resume; must avoid scripting the intended plan into the environment |

WorkArena is a later browser-oriented option. LongMemEval and CRAG complement the
above environments for memory and retrieval; neither substitutes for the whole
agent/application environment. Multi-turn conversation, cross-session memory,
process-restart recovery, and external business persistence are distinct claims
and require distinct acceptance evidence.

## Cost, Extensibility, and Risks

| Dimension | Public simulation | Small local environment |
| --- | --- | --- |
| Initial work | Existing data, operations and task expectations reduce authoring; adapter and dependency work remain | Author a bounded corpus, stateful operations and expected outcomes; keep this much smaller than an enterprise platform |
| Runtime dependencies | May require model/user-simulator services, downloads, extra runtimes or instance access depending on choice | Deterministic correctness checks can run without model APIs; optional real-model effectiveness checks remain separate |
| Targeted fault injection | Follow existing extension points or maintain a benchmark-specific change | Direct control of stale facts, unavailable tools, side effects and continuation |
| Extending behavior | Additional domains or tasks can reuse established environments; modifications can reduce score comparability | Easy to add focused cases, but all realism/diversity and maintenance are our responsibility |
| External credibility | Standard tasks allow independent comparison when original protocol is preserved | Provides inspectable engineering evidence, not independent benchmark performance |
| Main failure mode | Optimize for the benchmark's policy/context conventions or spend the project on environment integration | Create an environment tailored to one expected sequence and mistake passing it for general capability |

Public and local environments can both run locally. The meaningful distinction
is who defines the environment and acceptance protocol, not where it executes.

## Recommended E3 Progression

First review the following complete behavior slices, without requiring complete
standalone RAG, memory or workflow subsystems up front:

| Slice | Complete observable behavior | Capability increment | Proposed acceptance evidence |
| --- | --- | --- | --- |
| 1. Grounded assistance | Given an underspecified need, clarify when necessary, retrieve applicable evidence, and answer with sources or explain that evidence is insufficient | Service/knowledge discovery, RAG, provenance and bounded context | Correct evidence association; relevant clarification; no unsupported answer; key evidence survives irrelevant context within the defined budget |
| 2. Stateful handling | Use grounded information to propose and execute an authorized operation, wait for an external change, then resume and verify the result | Case coordination, tool integration, outcome semantics and recovery | Stable business reference; observed effect; continuation in a new interaction; no blind duplicate execution; distinct pending, unknown and accepted results |
| 3. Useful cross-session reuse | Start another related matter and reuse a relevant permitted preference or prior reusable fact, while checking new authoritative information | Memory selection, update, provenance and validity | Relevant reuse across conversations; corrections supersede old information; unrelated or other-employee memory is excluded; task progress remains in cases |
| 4. Collaboration and composition | Extend the same mechanisms to recipient handoff, then multiple branches and node/root acceptance | Multi-employee views and task-tree coordination | Traceable handoff, preserved partial completion, branch isolation and evidence-backed root completion |

Slice 1 was selected for requirements/design and is now deferred behind the UI baseline, not a claim to deliver all six E1
capabilities at once. Grounded consultation is an E1-supported outcome; operations,
continuity and memory follow as extensions. Each slice still needs learner-led requirements/design,
concrete files/helpers, appropriate tests, and an implementation assignment.

### Minimal Local Environment Boundary

Supply only what selected slices require:

- A small attributed knowledge/service corpus with relevant and irrelevant material.
- Explicit actor and access context for the chosen cases.
- Stateful operations for the operational slice, returning observations and references.
- Controlled external updates and fault injection, with independently checked outcomes.
- Reproducible reset and observation of the environment state for correctness tests.

Do not build an enterprise admin UI, complete approval platform, SSO, generic
workflow engine or framework of interchangeable transports. Do not preselect MCP,
SDK or CLI as mandatory. The simulator describes available operations and facts;
it must not supply the assistant's answer, internal memory or required plan.
Answer labels and hidden test expectations stay outside the agent's input.

### Later External Environment Check

After a working internal path, prefer a narrow tau-bench text-domain adapter for
policy/tool interaction, or its knowledge domain for retrieval, according to the
capability being checked. AppWorld is an alternative when API composition is the
priority. Do not integrate both before there is a concrete benefit. Use a separate
adapter to translate environment tools/observations without embedding benchmark
details throughout the assistant's planning and case logic.

LongMemEval/CRAG can later supply additional memory/retrieval cases. Any selected
subset, changed tool, altered episode, or added cross-session behavior must be
reported as a custom adaptation, not a standard benchmark score. Keep unseen
cases separate from development examples when effectiveness evaluation is later
authorized. Cross-environment verification remains future work, not completed proof.

## Gates and Verification Limits

The learner accepted local-first plus a later public-environment check;
this is not permission to build the environment or run benchmark models. E3 stays
open until the first behavior and environment scope are reviewed and a concrete
dependency/verification breakdown is prepared.

During implementation, deterministic fake-model tests establish orchestration
and contract correctness. They do not demonstrate natural-language reasoning,
retrieval quality at scale, memory effectiveness, or production capacity. Reading
datasets and designing cases does not resume P13; broad benchmark/effectiveness
execution requires a later explicit request. No real model API calls, package
installs or Git commits are performed for this planning update.
