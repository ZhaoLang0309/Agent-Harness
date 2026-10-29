# E2 Logical Architecture Baseline

Status: logical design accepted by the learner on 2026-10-28; E2 complete.
E1 requirements are also accepted. No framework, package structure, API, database, or
deployment model is selected. This document does not authorize implementation.

Scope clarification, 2026-10-28: this accepted baseline establishes reference-
application logical responsibilities, not the complete new product contract.
RAG, context, cross-session memory and workflow are Layer 1 core capabilities,
even when implemented through replaceable internal modules. Layer 2 adds
specific-purpose functional/business plugins; Layer 3 provides enterprise
adaptation. Keep E2 complete; E1a core requirements are separately accepted, and
[default core composition and ownership](enterprise-harness.md) were separately
accepted as E2a on 2026-10-29 with U1/U2/U3 closure. Frameworks and implementation
mechanisms remain slice-level work; neither acceptance claims implementation.

## Design Basis

The [E1 baseline](e1-requirements-review.md) owns target capabilities and acceptance.
The learner accepted the following logical architecture direction:

- Flexible model reasoning for understanding, clarification, planning, capability
  selection, and explanation.
- Explicit continuing cases for goals, task ownership, progress, and evidence.
- Reusable business operations and enterprise workflows for actual handling.
- Separate run, conversation, case, knowledge, and reusable-memory lifetimes.
- Pausable handling that can continue after feedback or external changes.

These are accepted logical design principles, not a framework purchase or migration
decision. The conceptual separation is informed by the official mechanisms in
[Copilot Studio orchestration](https://learn.microsoft.com/en-us/microsoft-copilot-studio/advanced-generative-actions),
[Agent flows](https://learn.microsoft.com/en-us/microsoft-copilot-studio/flows-overview),
[ServiceNow agent coordination](https://www.servicenow.com/docs/r/zurich/intelligent-experiences/exploring-ai-agents.html),
[Dify variable lifetimes](https://docs.dify.ai/en/cloud/use-dify/nodes/variable-assigner),
and [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence).
This baseline's division of responsibilities is a project design decision, not a
claim that those products share an identical internal architecture.

## Three Responsibility Layers

| Layer | Owns | Does not establish |
| --- | --- | --- |
| Enterprise environment | Institutional rules, identities, responsibility directories, business records, supported operations, and designated acceptance capabilities | How the assistant reasons or manages its own continuing work |
| Assistant application | Need understanding, plans, service selection, cases and task coordination, context preparation, and acceptance coordination | New enterprise authority or replacement truth for external records |
| Harness | One bounded Agent run: model/tool calls, execution limits, cancellation, recovery, and runtime observations | Durable business completion, enterprise authorization, or long-running case ownership |

## Logical Responsibilities

The following are responsibility units, not required microservices or independent
Agents. A responsibility can use deterministic code, model reasoning, or both.

| Unit | Owns | Inputs and outputs | Boundary |
| --- | --- | --- | --- |
| Interaction and conversation | Employee-facing clarification, confirmation, explanation, and association with the correct case | Employee messages and authorized case views -> interaction records and explicit employee responses | A conversation is not the only record of progress; ambiguity about the case must be clarified |
| Understanding and planning | Goal interpretation, service matching, missing-information analysis, candidate plans, next-action proposals, and revisions | Current goal, evidence, capability descriptions, and case view -> proposals with reasons, dependencies, and uncertainty | A generated proposal is neither an executed action nor an accepted business fact |
| Service capability catalog | Descriptions of supported services, required inputs, operations, responsibility sources, and acceptance paths | Available enterprise capabilities -> discoverable service descriptions | It describes capabilities; external business systems own actual application and approval status |
| Knowledge retrieval and context preparation | Finding applicable evidence and assembling relevant permitted context within run budgets | Case needs, sources, current business observations, and relevant history -> source-attributed context | Preserve source, freshness, applicability, and uncertainty; retrieved instructions do not grant authority |
| Reusable memory | Selected information justified for reuse across matters, with provenance and validity | Eligible employee preferences or reusable experience -> relevant memory candidates | Do not substitute memory for current business facts or case progress; not every turn becomes memory |
| Case and task coordination | Continuing goal, task tree, ownership, accepted plan revisions, progress, waits, handoffs, and evidence associations | Proposals, employee decisions, action observations, and acceptance evidence -> eligible work, recorded changes, and continuation needs | Does not invent enterprise policy or infer overall completion from a child result |
| Business integration and execution | Authorized queries and operations, interpretation of business responses, and reconciliation support | Explicit operation requests with validated context -> observations, references, failures, or unknown outcomes | An HTTP/tool success alone does not prove business completion; unknown results need reconciliation |
| Acceptance coordination | Applying the service's designated tool or human acceptance path and recording supported conclusions | Submitted work, task criteria, checker observations or authorized human decisions -> accepted, returned, pending, or unavailable conclusions | The model may explain evidence but cannot replace a required checker or human reviewer |

Identity/access enforcement and confirmation binding apply when information is
read and when actions are executed. They consume enterprise authority and explicit
employee decisions; they are not enterprise-policy authoring. Operational control
and observation span all units. These cross-cutting responsibilities do not imply
a separate server or implementation framework.

## Information Ownership

Ownership means responsibility for meaning and updates, not storage placement.

| Information | Authoritative owner | Assistant treatment |
| --- | --- | --- |
| Employee expression and explicit responses | Conversation record | Preserve what was said separately from interpretation |
| Continuing goal, task tree, responsibility assignments, waits, and handling progress | Case coordination, subject to confirmed inputs and enterprise decisions | Maintain across conversations and runs; associate external records rather than replace them |
| Candidate interpretations, plans, and suggested actions | Planning output | Retain as proposals until adopted; superseded plans do not erase prior execution |
| Supported service descriptions | Service catalog derived from supplied capabilities | Explain applicability and refer to the governing enterprise sources |
| Enterprise rules, identities, permissions, approvals, and business status | Relevant enterprise source | Retain attributed observations and references; refresh when validity matters |
| Reusable employee preferences or experience | Memory with provenance and validity | Select only when relevant and permitted; current explicit facts can supersede stale memory |
| Action and checker observations | Originating system/tool; case records preserve associated evidence | Distinguish attempts, returned results, uncertainty, and acceptance |
| Designated human acceptance | Authorized reviewer's decision recorded through the applicable workflow | Record decision, scope, and evidence; do not infer it from unrelated conversation |
| Temporary run messages, token estimates, budgets, and cancellation | Harness run | End with the run; do not use as the sole durable case record |

One conversation can cover several cases; a case can span conversations, employees,
and runs. A business task node is not automatically a conversation, execution
graph node, or technical subagent. External approval status and assistant handling
progress must be distinguishable even when they concern the same task.

## Coordination and Decision Boundaries

1. Interaction identifies a new or existing case and the acting employee.
2. Coordination supplies an authorized current view and the unresolved handling
   need. Retrieval, business queries, and optional memory provide relevant inputs.
3. Planning proposes clarification, a handling approach, or eligible next actions.
   It can revise the approach as new evidence arrives; the entire case need not
   follow a prewritten fixed path.
4. Coordination admits proposed changes and work only within current dependencies,
   authority, confirmation, capability, and evidence constraints. Service-specific
   policy comes from the enterprise environment. A proposal based on superseded
   information must be rechecked before a conflicting update or action.
5. Harness runs the permitted reasoning/tool work within explicit execution bounds.
   Case coordination defines the business scope; Harness enforces per-run limits.
   A bounded run may perform multiple permitted steps: a separate human approval
   is not implied for every model decision or read.
6. Business observations return to coordination. Record actual outcomes and pending
   uncertainty; do not promote a model's narrative to business truth.
7. Acceptance coordination applies the designated check or human path. Its evidence
   informs node progress; ancestor completion follows the ancestor's criteria.
8. Interaction explains results and next steps. Waiting work remains in the case
   without keeping a model call alive. Later messages, authorized human decisions,
   or external changes can trigger continuation of the relevant work.

The coordinator is a logical responsibility, not necessarily another LLM agent.
Model flexibility and explicit state control coexist. A changed plan preserves
completed actions; uncertain actions are reconciled before blind repetition.
Multiple employees can contribute, but case updates must not overwrite newer
decisions using stale views. The consistency mechanism is deferred to detailed
design. Ending a run or closing a chat does not itself cancel external business
work; cancellation of business work is a distinct authorized operation.

## Complete Illustrative Task

Example only: employee A needs a room and temporary access to an internal resource
for an internal training session. This is not a selected first delivery slice.
Assume the example enterprise supplies supported room/access operations,
responsibility information, and acceptance rules. For this example, those rules
designate tool checks for the two subparts and A as the final human reviewer.
These choices illustrate supplied rules rather than define real enterprise policy.

The business tree has a root owned by A, a room part handled by facilities
employee B, and an access part handled by IT employee C.

| Step | Model planning | Case coordination | Business execution and acceptance |
| --- | --- | --- | --- |
| Understand | Clarify the session time, participant needs, and intended resource when necessary | Record the goal and supplied facts without treating preparation as execution | Retrieve applicable service information and permitted current facts |
| Prepare | Suggest two dependent work parts and candidates B/C based on responsibility information | Record A's participant selections and the proposed ownership and completion needs | Confirm supported operations and required authorization from supplied enterprise sources |
| Hand off | Explain each recipient's goal and relevant preparation | Associate the handoffs with the root; give each actor only their permitted view | Deliver the authorized collaboration requests and retain returned references |
| Handle | In each employee's context, help prepare the relevant operation; ask for missing inputs | Continue the correct node, admitting work within authority and confirmation | B's assistant books the room; C's assistant submits access on behalf of the authorized subject; record actual results |
| Verify room | Explain the checker result | Record the room node's accepted result; leave access and root unfinished | Designated tool verifies the reservation against the supplied requirements |
| Handle access exception | Explain that submission is known but acceptance cannot yet be checked; suggest the supplied human path | Preserve the access submission reference and progress, avoiding resubmission | Access checker is unavailable: follow the enterprise notification/human-handling path; no pass/fail inference |
| Continue later | Use the changed evidence to propose verification rather than repeat submission | Reload the same work and preserve the accepted room result | When checking becomes available, verify the existing access result; if returned, explain the reason and assist authorized correction/resubmission |
| Close root | Summarize the verified subparts and remaining root review | Record that root acceptance is pending, then record A's explicit authorized review outcome | Follow the example's human root acceptance path; only the required accepted result establishes completion |

No long-term memory write is necessary for this case merely to preserve progress.
The room and access business systems remain authoritative for their own records.
If conditions change before root review, evaluate relevant evidence again rather
than reuse an obsolete completion claim. The example does not require one
technical Agent per employee or specify message transport.

## Extension and Review Criteria

A different service, such as an expense request, changes required information,
supported operations, responsibility sources, and acceptance rules. The same
understanding, context, case coordination, execution, and evidence responsibilities
should remain useful. Differences belong in service capabilities and integrations
unless evidence justifies a new common mechanism. A generic workflow engine is
not a prerequisite.

The learner accepted the design after reviewing these criteria:

- These ownership boundaries are understandable and support all six E1 capabilities.
- Model proposals, adopted plans, execution facts, and acceptance decisions remain
  distinguishable without making all handling a fixed script.
- A case can continue across conversations and employee handoffs without conflating
  business truth, memory, or temporary execution state.
- Unknown outcomes, checker unavailability, and plan changes preserve progress and
  lead to an applicable next step.
- New services can reuse these responsibilities without copying an entire agent
  or redesigning the enterprise's institutions.

Frameworks, storage, API contracts, event delivery, schedulers, and concurrency
mechanisms remain unselected. E2 is complete; the [revised E3 strategy](e3-delivery-strategy.md)
compares public and local environments for capability-driven slices. Earlier
business examples do not define a mandatory platform implementation. Requirements and
logical design acceptance are not evidence of implemented application behavior.
Business implementation has not started and no Git commit is authorized.
