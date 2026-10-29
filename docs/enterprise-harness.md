# Enterprise General-Purpose Harness: Product and Core Architecture

Updated: 2026-10-29. E1a core requirements and E2a logical architecture are
accepted by the learner. E2a includes CO/CX/UB/PC/LC/AS principles and U1/U2/U3
closure below. The accepted delivery route now puts a basic UI Agent before
enterprise enhancements; E3 RAG/context refinement is deferred.
Detailed mechanisms, numerical parameters, component selection and implementation
assignments remain open. Acceptance does not claim implemented capability or
authorize framework selection, code, benchmark execution or Git commits.

## Current Delivery Route

Accepted on 2026-10-29: first make the existing runtime a usable general-purpose
Agent with one UI client; then enhance toward the enterprise target one concrete
need at a time. See [UI baseline review](ui-agent-baseline.md). RAG, advanced
context, cross-session memory and continuing workflows remain Layer 1 target
capabilities, but are not UI baseline prerequisites. Local service plus browser
is selected and implemented; the UI guide records scope and evidence.
Accepted enterprise principles below constrain relevant later work; they do not
mandate implementing every module before the first useful release.

## Product Positioning and Layers

Provide an integrated enterprise Agent foundation with usable defaults. Enterprises
connect their models, knowledge, identity, operations and existing procedures;
they should not need to assemble retrieval, context, memory and workflow systems
from unrelated primitives before getting useful behavior.

| Layer | Delivered responsibility | Project priority |
| --- | --- | --- |
| 1. Enterprise general-purpose Harness core | Runtime, strong reusable RAG, context management, cross-session memory, planning, continuing tasks/workflows, tool execution, governance and observation, composed with defaults | Highest; the project's primary product |
| 2. Optional functional/business plugins | Specific-purpose behavior, workflows, tools or connectors that reuse Layer 1, such as expense handling or IT-service assistance | Secondary; validate useful extension after core paths work |
| 3. Enterprise adaptation/customization | Enterprise sources, credentials, identities, permissions, organizational mappings, systems, rule mappings and justified local changes | Provide examples and stable boundaries; do not implement a complete enterprise platform |

RAG, context, memory and workflow are Layer 1 product capabilities. Their internal
implementations may be modular, configurable or replaceable; that does not move
them into Layer 2. A core capability need not execute on every request or load all
resources eagerly. Enterprise configuration is still needed for private systems;
default delivery means a documented working composition, not invented authority
or automatic discovery of inaccessible enterprise facts.

## E1a Accepted Layer 1 Requirements

Acceptance: the learner approved the Chinese core-requirements review and asked
to incorporate the seven risk/omission supplements before completing E1a on
2026-10-28. The following capabilities are core product scope; staged delivery
must distinguish actual supported behavior from the complete product target.

| Capability | Default delivery | Enterprise input | Replaceable implementation |
| --- | --- | --- | --- |
| Runtime and model access | Bounded model/tool loop, sync/async/streaming paths, explicit outcome, cancellation and cleanup | Model configuration, credentials and resource constraints | Model adapter, estimation and resource policies |
| RAG | A selected mature retrieval solution integrated with source-attributed evidence, scope/validity handling and explicit insufficient/conflicting/unavailable outcomes | Knowledge sources and their access/applicability metadata | Parsers, connectors, retrieval/index/reranking backend and supported configuration |
| Context | Compose current need, relevant conversation, evidence, memory and tool observations within declared input budgets | Relevant actor/task context and budget overrides | Selection/compaction policies and estimator |
| Cross-session memory | Selective write/read, provenance, update/expiry and isolation, distinct from business progress | Allowed information scope and retention requirements | Storage, retrieval and memory policies |
| Understanding and planning | Interpret goals, clarify gaps, select available capabilities and revise proposed actions using observations | Capability descriptions, domain terminology and constraints | Model/prompt/strategy implementation |
| Continuing task/workflow coordination | Maintain goals, dependencies, ownership, waits, resume, handoff and evidence-backed completion with automatic/human review paths | Existing business procedures, completion criteria and review authority | Persistence and coordination implementation, continuation sources |
| Tools and execution | Capability registration, argument/result semantics, enforced scope/confirmation, observations and unknown-outcome handling | Available operations, credentials, side-effect and reconciliation semantics | API/SDK/MCP/CLI and other adapters |
| Governance and observation | Carry identity/scope, apply restrictions at information/action boundaries, correlate evidence/actions/outcomes and expose diagnosable failures | Trusted identity/authorization/notification sources and exposure policies | Policy integrations, observation sinks and deployment controls |

Default implementations can reuse mature frameworks/products. Select them against
enterprise knowledge/query/workload profiles; do not invent retrieval algorithms
or a generic workflow engine as a learning prerequisite. There is no requirement
to ship every possible backend. The product needs a coherent default path and
documented replacement boundaries, including composition and evidence behavior.

Required enterprise inputs are conditional on the capability being used. Knowledge
consultation does not require an approval platform or transactional business API.
Missing required configuration identifies the affected capability and reason;
the core must not invent credentials, authority or environment facts. The default
reference setup supplies clearly labeled sample knowledge/actors/tools and may
use deterministic models for offline correctness. It does not prove live-model
quality or production readiness.

### Accepted Capability Boundaries and Observable Criteria

| Capability | Boundary | Observable acceptance |
| --- | --- | --- |
| Runtime/model access | Ending a run does not establish business completion or permit replaying side effects | Budgets/cancellation/errors produce explicit outcomes and cleanup; concurrent runs do not mix state; retries respect action uncertainty |
| RAG | Source evidence is not a permission grant or replacement for current business queries | Attributed, applicable evidence supports representative answers; required conditions are retained; unsupported/conflicting/unavailable evidence is distinguished; inaccessible content is excluded; replacement corpus/config uses the same core path |
| Context | Current model input is not the sole durable state; selection must not turn guesses into facts | Relevant need/clarification/evidence fit the declared estimate budget, selection is inspectable and essential-context overflow is explicit; estimates and actual usage remain distinct |
| Cross-session memory | Not all chat becomes memory; memory is not the task ledger, permission authority or live business record | Related valid facts survive conversation changes; updates/expiry/deletion affect later reuse; irrelevant/other-subject information is excluded; write/read provenance is inspectable |
| Understanding/planning | A proposal does not authorize, execute or accept work; simple consultation need not form a task tree | Decisive gaps are clarified; proposed actions map to available capabilities; revisions preserve execution facts; unsupported goals/actions are explicit |
| Task/workflow coordination | Enterprise constraints come from supplied authority; closing a chat does not automatically cancel external work | Saved tasks can be loaded after restart, waits do not require a live model call, resumed work verifies necessary facts, child/root and submission/acceptance are distinct, and handoffs/returns preserve progress |
| Tools/execution | Transport success is not business success; adapters/plugins cannot bypass core constraints | Missing inputs, denial, tool faults, business failure and unknown outcomes are distinguishable; reconciliation paths exist; supported replacement preserves common semantics |
| Governance/observation | Task or reporting relationships do not expand authority; traces cannot leak excluded data | Evidence, actor, actions and outcomes are correlated; failure origin is diagnosable; restrictions survive module replacement, plugin calls and task continuation |

### Accepted Cross-Cutting Supplements

| ID | Requirement | Observable acceptance and limit |
| --- | --- | --- |
| CR-1 Delivery truth and usable defaults | Distinguish complete core scope from each stage's supported, limited and undelivered behaviors; ship documented working defaults and necessary configuration | A supported reference setup runs without manually assembling the general capability stack; unsupported scope is explicit. Extension points do not substitute for delivered capability |
| CR-2 Safe continuation | Distinguish confirmed results, unexecuted work and uncertain effects after interruption or crash | An action that may have succeeded before progress was saved is reconciled before repetition; if reconciliation is unavailable, preserve uncertainty and hand off. Do not promise universal automatic recovery or exactly-once external execution |
| CR-3 Concurrent/stale updates | Concurrent or duplicate inputs must not lose confirmed progress or cause repeated advancement; stale decisions must recheck necessary conditions | Repeated feedback and competing task changes preserve accepted results; conflicting/outdated actions are rejected, refreshed or explicitly reported. No production-scale concurrency target is implied |
| CR-4 Data/access lifecycle | Cached, copied and saved information retains source, validity and access obligations | Permission revocation, source changes and deletion affect relevant future reuse/resumption checks. Define deletion/invalidation scope and disclose copies/records outside that scope; do not invent enterprise retention rules |
| CR-5 Explicit degradation | Distinguish capabilities essential to the current task from auxiliary ones | Essential failure stops affected behavior; allowed continuation exposes limitations. Never claim an unsuccessful save, verification or operation succeeded. A capability auxiliary to one task still belongs to Layer 1 product scope |
| CR-6 Continuing-work budgets | Bound aggregate model/tool/recovery consumption across task continuation and child work, not only one invocation | Limits stop further work with preserved progress and a clear reason; children cannot evade parent constraints. Accounting mechanisms and numeric limits are E2a/E3 decisions |
| CR-7 Representative evidence | Define representative knowledge, queries, tasks, faults and workload boundaries before capability acceptance | Component features, deterministic integration correctness, real-model effectiveness and capacity are reported separately. No production claim follows from a tiny corpus or fake model; this does not resume P13 |

Configuration/version changes and module lifecycle/replacement mechanisms are
reserved for E2a. E1a accepts the behaviors above without choosing schemas,
storage, framework, migration rules or lifecycle implementation.

## E2a Accepted Coordination Principles

Accepted by the learner on 2026-10-28. These establish logical ownership and
update semantics, not a storage, locking, event-delivery or deployment mechanism.

1. **CO-1 Unified progress ownership.** One logical task-coordination entry owns
   progress updates. Modules return model proposals, tool observations and
   acceptance results rather than independently asserting task completion.
2. **CO-2 Applicable updates.** Before accepting a progress change, check the
   task/object, supporting basis and current relevant conditions. A model
   suggestion, a business observation and an acceptance decision have distinct
   meanings and must be interpreted within their scope.
3. **CO-3 Duplicate/stale/effect handling.** Duplicate input must not advance work
   twice; stale proposals must not execute; actual external effects must not be
   discarded because the originating plan is old. Preserve facts and reconcile
   their relationship to the current goal.
4. **CO-4 Separate records.** Preserve observed facts, proposed/adopted plans and
   completion conclusions distinctly. Replanning must not erase execution history.
5. **CO-5 Logical centralization, concurrent work.** Independent tasks and
   nonconflicting work may proceed concurrently. A single logical update owner
   does not imply a global serial worker, one process, or one technical Agent.
6. **CO-6 External uncertainty.** When an external effect is uncertain, reconcile
   or hand off before repetition. Local state alone cannot prove business success
   or failure, and centralized coordination does not guarantee exactly-once
   external execution.

The coordinator owns common update checks and progression, not retrieval
algorithms, tool internals or enterprise-specific policy authoring. Design of
atomic acceptance, duplicate detection, concurrent updates and reconciliation
remains pending; the principles do not themselves implement those guarantees.

## E2a Accepted Context Collaboration Boundaries

Accepted by the learner on 2026-10-28. These assign responsibilities across RAG,
memory, business observations and model input; exact contracts and fallback
mechanisms remain open.

1. **CX-1 Source responsibilities.** RAG, memory and business adapters supply
   traceable content with its source, information nature, subject/scope, permitted
   use and available validity/uncertainty information. They enforce applicable
   source-side restrictions rather than postponing all control until generation.
2. **CX-2 Trusted scope and necessary conditions.** Governance and coordination
   supply trusted identity, current task scope and relevant use constraints, and
   determine which facts/permissions require revalidation for the current purpose.
   A model, memory item or retrieved passage does not grant authority.
3. **CX-3 Context selection and composition.** After applicable admission checks,
   context management selects, attributes and organizes relevant information
   within the input estimate budget. It preserves information nature and source
   limits rather than treating RAG, memory and live business observations as
   interchangeable truth. It does not own the enterprise permission system.
4. **CX-4 Runtime guard.** Runtime checks the final request against input and
   execution limits, including protocol/tool overhead where present. This final
   guard does not substitute for earlier source access and applicability checks.

Permissions must be respected at relevant reading, reuse, presentation and action
boundaries. Historical observations and saved context do not automatically remain
current on resumption. Budget pressure cannot grant access or erase a material
condition/conflict to manufacture a supported answer. UB-1 through UB-4 below
establish uncertainty and budget behavior; concrete triggers and allocation are
still under discussion.

## E2a Accepted Uncertainty and Budget Principles

Accepted by the learner on 2026-10-28. These are policy principles, not a choice
of framework, model, token threshold or implementation algorithm.

1. **UB-1 Unverified permission.** If permitted use cannot be established, stop
   using affected content and seek verification or rule-governed handoff. An
   uncertainty label or unprivileged user confirmation does not authorize access.
   Existing trustworthy authorization still valid for this use is not equivalent
   to having no permission evidence.
2. **UB-2 Purpose-sensitive validity.** With access established, uncertain validity
   may support an explicitly historical account, not an unsupported current fact.
   Pause affected actions or acceptance until necessary facts are verified;
   unaffected supported work may continue. No universal freshness interval or
   automatic latest-document preference is established.
3. **UB-3 Faithfulness before adaptation.** Under input pressure, first remove
   redundancy and preserve complete necessary evidence; then consider validated
   compression or dependency-managed decomposition. Do not erase key conditions,
   conflict, provenance or scope to create an apparently supported answer.
4. **UB-4 Aggregate limits and honest fallback.** Extra retrieval, compression,
   model calls and substeps consume the same continuing-work budgets. When
   necessary conditions or resources remain insufficient, provide a bounded
   partial result, ask clarification, wait or hand off rather than evade limits
   or claim unsupported completion.

PC-1 through PC-3 below establish path control. Illustrative budget numbers from
discussion remain examples, not accepted defaults or exact provider token counts.

## E2a Accepted Processing Path Controls

Accepted by the learner on 2026-10-28. These refine UB-3/UB-4 without choosing a
compression algorithm, decomposition implementation or numerical budget profile.

1. **PC-1 Need-based adaptation.** Change processing paths only when an input
   limit or actual information-organization need requires it. Prefer faithful
   deduplication/selection before more costly or lossy adaptation; process directly
   when admitted necessary information fits and remaining resources suffice.
2. **PC-2 Feasible steps and finish.** Before decomposition, check that substeps
   and final integration are feasible, including evidence dependencies and source
   traceability. Reserve closing/integration resources before allocating substeps;
   all steps share the same continuing-work limits. Reassess the remaining plan
   after observations rather than assume local fit proves whole-plan feasibility.
3. **PC-3 Progress or explicit stop.** Each adjustment must make substantive
   progress. Do not repeat unchanged failing work or destroy necessary conditions/
   provenance to fit. If evidence, validity/permission or resources remain
   insufficient, stop affected work and provide an honest partial result,
   clarification, wait or handoff. Reporting a limit need not spend another model
   call. Cancellation and applicable hard limits remain enforced throughout.

Precise thresholds, reservation/accounting mechanisms, validated compression
strategies and implementation acceptance cases remain slice-level design work.
LC-1 through LC-4 below establish configuration/lifecycle principles; precise
mechanisms remain open.

## E2a Accepted Configuration and Lifecycle Principles

Accepted by the learner on 2026-10-28. These do not select a hot-reload framework,
migration system, provider factory or resource-management implementation.

1. **LC-1 Stable run configuration, current external conditions.** Use an explicit
   model/tool/strategy/module configuration during a run. Revalidate relevant
   permissions and facts for their purpose; configuration stability does not freeze
   the enterprise world. Cancellation, deadlines and reached limits remain active.
2. **LC-2 Validate before resumption.** Check saved-state/capability compatibility,
   current conditions, confirmed versus uncertain effects and cumulative budgets
   before continuing. Preserve history; explicitly migrate, retain a still-allowed
   compatible old implementation, or pause/handoff. A matching interface shape
   alone is not semantic compatibility and does not justify silent replay.
3. **LC-3 Explicit resource ownership.** Identify who creates, borrows, shares and
   closes each resource. A run does not close borrowed shared clients; cancellation
   cleans its own resources without harming independent runs. Persisted task data
   survives run cleanup; waiting work need not retain a live model call.
4. **LC-4 Controlled replacement.** Default replacement affects new runs while
   existing runs finish or are explicitly cancelled. Prepare/validate replacement
   before switching, and retire old owned resources only after their consumers
   release them. Saved work has its own compatibility gate. Do not silently resume
   incompatible state or promise arbitrary in-flight hot swapping.

Record relevant configuration/version provenance without persisting secrets.
Creation failure must clean partially created owned resources; shutdown must not
claim unsuccessful persistence succeeded. Closing local connections does not undo
an external business effect. Exact drain, timeout, compatibility and migration
mechanisms remain proposals for review and slice-level implementation.

## E2a Accepted Default Composition Boundaries

Accepted by the learner on 2026-10-29:

1. **AS-1 Default composition owns assembly and lifecycle.** Resolve documented
   defaults and supplied configuration, prepare compatible capabilities, and
   create/borrow/share/close resources under the accepted ownership rules. Keep
   CLI-specific parsing, signals and presentation in its entry adapter.
2. **AS-2 Coordination owns task progression.** Route task proposals, observations
   and acceptance results through the unified logical progress owner. The default
   host assembles and connects that coordinator; it does not independently assert
   business completion or maintain another task ledger.
3. **AS-3 Runtime owns one bounded execution.** Reuse the current injected runtime
   for per-run model/tool iteration, limits, cancellation and cleanup. Neither the
   default host nor the coordinator reimplements that loop or turns RunController
   into durable task storage.

These are logical responsibility boundaries, not a public API/class or permission
to refactor current entry points. Detailed assembly sequencing and resource
mechanisms remain slice-level design work.

## Accepted Logical Module Collaboration

These are logical responsibilities inside Layer 1, not independent mandatory
processes or one technical Agent per employee. E2a closure accepts these boundaries
under CO/CX/UB/PC/LC/AS; exact contracts and implementation mechanisms follow
slice-level review and do not require independent services or a new model loop.

1. Interaction identifies the actor and current goal or continuing task.
2. Task coordination provides current progress, unresolved needs and constraints.
   For a new consultation, a durable business case need not be created by default.
3. RAG supplies relevant permitted evidence; memory supplies justified reusable
   information; business queries supply current external facts. They retain
   their different authority and validity meanings.
4. Context management selects and attributes these inputs within runtime limits.
5. Model planning proposes clarification, an answer, a plan or an operation.
   Current first-slice D1 remains application-triggered retrieval; later autonomous
   search is an extension strategy within the same core RAG capability.
6. Coordination and execution enforce dependencies, scope and required confirmation.
   Runtime owns the bounded run; the business adapter performs actual operations.
7. Observations and designated checks or human decisions justify progress updates.
   Plan text or tool transport success alone does not establish task completion.
8. Interaction reports the outcome or next step. Memory applies its own write
   policy; task progress persists through coordination rather than being stored
   as general memory. Later information can resume the relevant task.

A run may perform multiple permitted steps; this does not imply a human prompt
for each reasoning decision. Ending a run/chat does not itself cancel business
work. Unknown side effects require reconciliation rather than blind repetition.
Access controls and observation span the whole path, including retrieval and
memory, not only the final tool call.

## Information Ownership

| Information | Owner | Critical boundary |
| --- | --- | --- |
| Original messages and explicit confirmations | Conversation | Distinguish employee statements from model interpretation |
| Current run, budgets, attempts and cancellation | Runtime | Temporary execution state does not become a durable case by itself |
| Goals, task tree, ownership, waits, adopted plans and progress | Task/workflow coordination | Preserve observations across revisions and conversations |
| Documents, source rules and business status | Relevant enterprise source; core retains attributed evidence/references | RAG output and cached observations do not replace authoritative records |
| Selected reusable preferences/experience | Memory with provenance and validity | Do not use as the authoritative task ledger or permission grant |
| Candidate plans and relevance judgments | Model/strategy output | Suggestions require applicable execution/evidence constraints |
| Actual operations, checks and authorized human decisions | Source systems/reviewers, linked by coordination and observation | Submission, acceptance, child completion and root completion remain distinct |

Do not create competing state machines in the runtime, memory and task manager
for the same business progress. Exact schemas, APIs, consistency mechanisms and
storage are deferred to reviewed implementation slices.

## Layer 2 and Layer 3 Boundaries

A Layer 2 plugin supplies a specific function or business specialization through
core capabilities. It should not need to rebuild retrieval, memory, context or
workflow machinery. A reusable connector may be distributed as a plugin; its
enterprise endpoint, credentials and organizational mapping belong to Layer 3.

The core owns required validation, runtime limits, authority propagation, lifecycle
and observable result semantics. Extensions cannot bypass these by returning a
custom success message. Define only extension mechanisms needed by reviewed
plugins; a marketplace, hot-reload system or universal plugin framework is not
an immediate requirement.

## Phase 2 Core Delivery Background

The following is deferred background after UI baseline acceptance, not a fixed
module-building queue. Select one need and finish its engineering loop before
expanding. Every stage is Layer 1 work until it explicitly validates a Layer 2 plugin.
Sequencing a capability later does not make it optional product scope.

| Stage | Observable deliverable | Dependencies and acceptance focus |
| --- | --- | --- |
| 0. Core delivery review and gap check | Map current runtime mechanisms to required core contracts; review defaults, ownership and replacement needs | Reuse verified mechanisms; add only evidence-backed gaps; no automatic runtime rewrite |
| 1. Integrated knowledge/context | Default RAG and context composition answer/clarify/abstain with evidence in a local reference environment | Select mature solution against representative knowledge/query profiles; change corpus/config without business-specific core branches |
| 2. Stateful execution and continuation | Grounded planning invokes supported actions, preserves progress, waits, resumes and verifies results | Reuse stage 1 and runtime/tool controls; explicit references, uncertain outcomes and no blind duplication |
| 3. Cross-session reusable memory | A new related matter reuses valid information and handles updates while task progress stays separate | Actor/source boundaries and context integration; selective retention and isolation |
| 4. Complete coordination | Handoffs, multiple branches and automatic/human node/root acceptance cooperate | Extend stage 2; preserve partial completion, corrections and authorized visibility |
| 5. Default core composition and plugin check | The packaged defaults work together; a thin functional/business plugin reuses them | Verify configuration clarity, replacement contracts and no private duplicate core stack |
| Later external check | Adapt a bounded public environment to inspect portability | Local correctness first; protocol/version and evidence limits explicit; no benchmark/model run implied |

Common governance, diagnostics, tests and documentation accompany every stage.
Stages 3 and 4 may be reordered if reviewed dependencies justify it. No exact
files/helpers, framework, storage, deployment, SLA or implementation assignment
is fixed by this proposal. Hosted capacity and technical multi-agent delegation
still require their own reviewed need; P13 remains paused.

## Accepted Product-Level Acceptance

- A documented reference setup works with integrated defaults and supplied sample
  knowledge/tools; actual enterprise credentials are separate adapter inputs.
- RAG/context, memory and workflow are supported core capabilities with a coherent
  default composition, not mechanisms the enterprise must assemble from scratch.
- Required information and execution constraints survive backend replacement and
  plugin use; evidence and failures remain inspectable.
- Changing representative knowledge or business tools does not require business-
  specific conditionals throughout core planning and context logic.
- A plugin adds specialization using core services; enterprise configuration supplies
  real sources/rules instead of changing the core's definition for every customer.
- Deterministic checks establish engineering behavior only; real-model quality,
  capacity and production readiness require separate evidence.

## E1/E2/E3 Planning Impact

E1 and E2 completed reference-application review on 2026-10-28. Keep their existing
completed checklist entries and evidence. The internal service assistant remains
a reference application; service discovery, preparation and applicability are
representative queries, not the product's entire boundary.

- E1a is complete: default behavior, enterprise inputs, capability boundaries,
  observable acceptance and CR-1 through CR-7 were accepted on 2026-10-28.
- E2a is complete: CO/CX/UB/PC/LC/AS principles, minimal logical contracts,
  staged gap allocation and the cross-module responsibility walkthrough were
  accepted on 2026-10-29. Exact update/recovery/accounting/configuration/lifecycle
  mechanisms remain slice-level work, not implemented guarantees.
- E3 remains open but is deferred behind UI baseline acceptance. Grounded
  assistance remains a later enhancement candidate. UI1-UI3 now implement the
  local service/browser baseline; UI4 retains learner experience review. No
  enterprise framework or implementation is selected.

Prior local-first/public-later direction and first-slice D1 remain accepted.
All new implementation tasks still require learner-led requirements/design and
an explicit development assignment. E1a/E2a establish requirements/logical design
only; E3 remains incomplete and no implementation is assigned.

## E2a Architecture Review Agenda

CO-1 through CO-6, CX-1 through CX-4, UB-1 through UB-4, PC-1 through PC-3
and LC-1 through LC-4 plus AS-1 through AS-3
are accepted. U1/U2/U3 closure accepts the logical collaboration/ownership
boundaries. The mechanism questions below are explicitly deferred to the
relevant delivery slice; they do not keep E2a open or establish implementation:

| Decision area | Question to resolve | Initial direction for discussion |
| --- | --- | --- |
| Composition and control | How do request/run/task owners implement logical centralized coordination? | CO-1/CO-5 and AS-1/AS-2/AS-3 accepted; composition owns assembly/lifecycle, coordinator owns progress, runtime owns one execution; detailed contracts remain open |
| Information and updates | How are applicable, concurrent and duplicate changes safely accepted? | CO-2/CO-3/CO-4/CO-6 accepted; mechanisms remain pending; no competing progress ledger in memory or runtime |
| Evidence and context | How are accepted source/governance/context/runtime responsibilities applied? | CX-1 through CX-4, UB-1 through UB-4 and PC-1 through PC-3 accepted; exact contracts, compression implementation and numerical allocation remain open |
| Actions and recovery | What is recorded around an external side effect and how is uncertainty reconciled? | Separate action intent/observation from accepted progress; require adapter-specific reconciliation evidence without universal replay guarantees |
| Governance and degradation | How do accepted uncertainty policies apply at read/execution/resume boundaries? | UB-1/UB-2/UB-4 accepted; concrete task-required/auxiliary conditions and handoff policies still need design |
| Aggregate budgets | How do runs, retries and child work charge task limits without double counting? | Task-level accounting composes with run limits; preserve unknown usage separately from estimates |
| Configuration/version change | How are stable runs and compatible, authorized resumption enforced? | LC-1/LC-2 accepted; provenance and compatibility mechanisms remain open |
| Module lifecycle/replacement | How do owners create, share, drain, close and replace resources? | LC-3/LC-4 accepted; default composition, isolation and replacement mechanisms remain open |

No DI container, event bus, workflow engine, plugin manifest, storage mechanism,
API contract or migration technology is selected. Candidate mechanisms must be
checked against current implementation evidence before any refactor assignment.

## E2a Default Composition Proposal and Static Gap Review

Static inspection recorded on 2026-10-28; AS-1 through AS-3 accepted on 2026-10-29.
The host/coordinator/runtime responsibility boundary is confirmed. The following
assembly details and gap allocation remain proposals, not a selected public API,
class, framework or implementation assignment.

Working assembly proposal under the accepted boundaries:

1. Resolve supplied configuration and documented defaults, validate dependency/
   capability compatibility, and identify unavailable task-required capabilities.
   Keep command-line/environment parsing in the respective entry adapter; library
   imports must not start clients or discover enterprise systems implicitly.
2. Construct or borrow model/RAG/memory/task/policy/observation resources with
   explicit ownership. Clean partial owned construction on failure. Do not close
   borrowed resources or keep private mutable actor state in a shared provider.
3. Publish a ready, coherent capability/configuration view for new runs only after
   required preparation succeeds; trace relevant nonsecret configuration identity.
4. Route each request through trusted actor/session/task context, coordination and
   evidence preparation, then invoke the existing bounded runtime with dependencies.
   Do not implement a second model/tool loop or let the host directly assert task
   completion. Keep source of state transitions in the coordinator.
5. Stop admission during shutdown/replacement, finish or explicitly cancel owned
   in-flight work, preserve/report progress and close owned resources in dependency
   order. Specify stream/connection owner constraints and supported sharing.

Static findings below identify target gaps, not defects in accepted runtime
contracts. Existing tests were read where relevant, not rerun for this doc update.

| Area and source evidence | Current reusable behavior | Gap or decision to inspect before implementation |
| --- | --- | --- |
| [Public API](../src/agent_harness/__init__.py), [sync CLI](../src/agent_harness/cli.py), [async CLI](../src/agent_harness/cli_async.py) | Runtime accepts injected model/registry/limits; CLI assembles DeepSeek, instructions, trace, permissions and optional MCP | A channel-independent default core composition entry is absent from these paths; decide how CLI/library share assembly without moving terminal signals/presentation into the core host |
| [RunLimits](../src/agent_harness/config.py), provider constructors | Validated frozen run limits; provider configuration and environment resolution exist | No unified core profile/version/ownership record for RAG/memory/task defaults; do not inflate RunLimits into a whole application configuration |
| [RunController](../src/agent_harness/runtime_controller.py), [registry](../src/agent_harness/tool_registry.py) | Per-invocation controller, structural registry snapshot, immutable definitions retaining handlers | This is not a deep snapshot of handler/provider state, enterprise facts or policies; inspect actor isolation and configuration binding for shared resources |
| CLI exit stacks, [MCP owner](../src/agent_harness/mcp_client.py), provider close methods | CLI owns created clients; MCP has an owner task, configuration copy, discovery snapshot and cleanup | Generalize ownership only for actual new resource needs; define dependency order, readiness, partial failure and drain behavior without assuming MCP scopes may be closed from any task |
| [ConversationSession](../src/agent_harness/cli_session.py), [session persistence](../src/agent_harness/session.py) | Completed conversation continuation; save-before-replace; atomic file replacement | Not unfinished task recovery, a memory store, action ledger or a version migration gate; preserve its current contract and define separate continuing-state needs |
| [Context preparation](../src/agent_harness/context_preparation.py), tool/model abstractions | Input estimates, valid whole-turn reduction, final per-request guard and injectable execution | No assembled default evidence/context/memory path; inspect integration before changing runtime signatures or adding hooks |
| [ToolContext](../src/agent_harness/tool_registry.py), [permissions](../src/agent_harness/permissions.py), console approval | Workspace/cancellation context and execution permission callback | Enterprise actor, subject, read scope, freshness and resume checks are not represented by console confirmation alone; decide placement without conflating authority and confirmation |
| [Run events](../src/agent_harness/event.py), usage/recovery | Per-run correlation, attempts, observed/unknown usage and bounded recovery | Continuing-task budgets, reservations, compatibility provenance, duplicate updates and business reconciliation need additional reviewed contracts; per-run evidence is not a durable task ledger |

Prioritize assembly/configuration/ownership boundaries for the first knowledge
slice; add only its required evidence/context integration. Durable task, memory,
budget and recovery mechanisms follow their planned core increments rather than
become prerequisites to implementing every module at once. All remain Layer 1
delivery scope. No framework, code change or refactor is assigned by this review.

## E2a Closure Review Before E3

Accepted closure, 2026-10-29: the learner approved U1, U2 and U3 and requested E2a
completion. This records logical design acceptance and the responsibility
walkthrough; it does not claim executable tests, implemented core capabilities,
component selection or measured model effectiveness.

### U1. Accepted Minimal Logical Contracts

| Boundary | Logical delivery | Essential meaning |
| --- | --- | --- |
| Composition -> coordination | Prepared capabilities, configuration provenance and trusted request scope | Configuration readiness is not task completion |
| Sources -> context | Content/evidence, source, scope, validity and limitations | Knowledge, memory and live business observations retain different authority |
| Coordination -> context | Goal, relevant conditions, progress and applicable limits | Current accepted state is distinct from a model proposal |
| Context -> runtime | Admitted, attributed, bounded model input or an explicit blocker | Input readiness does not itself grant business authority |
| Runtime -> coordination | Run result, actual observations, usage and termination reason | A completed run is not an accepted business task |
| Acceptance -> coordination | Tool/human decision for a specified object and scope | Child acceptance does not automatically complete an ancestor |

Keep not-yet-delivered capability, missing configuration, transient unavailability,
denial and unknown outcome distinguishable. Exact types, fields, event payloads
and configuration syntax remain slice-level design.

### U2. Accepted Staged Gap Allocation

The first knowledge/context increment requires a reusable default composition
boundary, its minimal configuration and owned/borrowed resource handling, explicit
actor/source/evidence scope, RAG/context integration, bounded input and diagnostic
failure behavior. Reuse current runtime/CLI/MCP mechanisms rather than rewrite
the model/tool loop.

Later Layer 1 increments deliver durable tasks/actions/reconciliation, memory,
cross-run budget reservation, complete branching/acceptance and relevant migration
mechanisms. Their absence must be disclosed, not hidden by success-like stubs.
Any extra calls/retries performed by the first increment still share its supported
request limits. Later sequencing does not reclassify these core features as
optional Layer 2 plugins. E3 chooses concrete dependencies/files/helpers.

### U3. Accepted Responsibility Walkthrough

Normal path: composition resolves configuration and owns/borrows resources ->
coordination establishes the goal and trusted scope -> sources provide permitted
evidence -> context composes bounded input -> runtime executes -> coordination
interprets the result -> interaction returns supported output or explicit limits.

| Condition | Responsible behavior |
| --- | --- |
| Required configuration missing | Composition identifies affected capability without publishing a misleading ready setup |
| Initialization partially fails | Creator closes owned partial resources without closing borrowed dependencies |
| Source unavailable or permission unverified | Source reports the condition, governance applies the use boundary and coordination selects the allowed stop/degradation path |
| Essential input cannot fit | Context reports the blocker, coordination adapts only within accepted path/budget rules, and runtime retains the final guard |
| Cancellation | Runtime cleans its work; host respects shared resource ownership; no unverified save or business cancellation claim |
| Unsupported durable resumption | Report the unsupported capability; do not represent old completed conversation history as recovered business work |

The walkthrough is design evidence, not executed behavior. E2a is now complete.
Remaining framework/product/storage selection, concurrency/transaction algorithms,
exact schemas, numeric budgets and implementation mechanisms belong to reviewed
E3 slices; a universal plugin/migration/deployment platform is not a prerequisite.
E3 does not begin code or real-model/benchmark execution without assignment.
