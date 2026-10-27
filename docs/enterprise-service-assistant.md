# Enterprise Internal Service Assistant: Requirements and Architecture Draft

Status: top-level discussion draft, recorded on 2026-10-27. This document describes
the target application and its logical boundaries. It does not claim these
enterprise capabilities are implemented. Detailed workflows, API contracts,
database design, deployment topology, and technology selection remain open.

## Context and Direction

The project is moving from runtime-foundation exercises toward applied Agent
engineering. The existing Harness remains a reusable execution foundation. The
new application direction is an enterprise internal service assistant.

All users are employees. An employee may act as a requester, subject, handler,
owner, or approver in different matters. These responsibilities and permissions
remain distinct even though the product has a unified entry point.

IT services and employee onboarding are contrasting examples for checking the
abstraction. Neither is selected as the first detailed implementation workflow.
No employee-only or HR-only first-version scope is fixed by this draft.

## Business Goal

Enable an employee to express an internal service need in natural language. The
assistant understands the goal, gathers the necessary evidence, proposes a
handling approach, advances authorized work with appropriate confirmation, and
reports verifiable progress and outcomes.

The business goals are to:

- Reduce the effort required to find the right service, understand requirements,
  supply missing information, and follow progress.
- Connect knowledge and business operations so answers have sources and actions
  have identifiable objects, constraints, and observable results.
- Support continued handling across clarification, external waits, handoffs,
  interruptions, and later conversations.
- Keep execution within authority, confirmation, business rules, and resource
  limits.
- Add services through shared capabilities while retaining service-specific rules.

A useful outcome may be a grounded answer, analysis, a proposed approach, a
business request, or a verified progress update. Each service defines its own
completion criteria. Submission and approval are different business facts.

## Top-Level Functional Requirements

| Capability | Requirement |
| --- | --- |
| Need understanding | Identify the goal, objects, constraints, ambiguity, missing information, and changes in intent. |
| Service discovery and routing | Determine whether available services can handle the need and which capabilities must cooperate. |
| Information acquisition | Obtain applicable knowledge, business facts, and relevant history with source, scope, and freshness information. |
| Analysis and planning | Propose a handling approach, action dependencies, confirmation needs, and verification conditions. |
| Case progression | Coordinate execution, clarification, external waits, handoff, interruption, and resumption. |
| Outcome verification | Use evidence to distinguish completed, failed, unknown, and pending business outcomes. |
| Interaction continuity | Continue the right matter across turns and conversations without mixing people, objects, or cases. |
| Runtime governance | Enforce authority and execution bounds, record decisions and outcomes, and support diagnosis and quality assessment. |

Consultation can finish after a grounded answer. Business changes require the
appropriate execution and verification path. Clear rules may use deterministic
logic; model reasoning is used where language understanding, evidence synthesis,
or uncertainty handling is needed.

## Core Concepts

| Concept | Meaning |
| --- | --- |
| Employee and authority context | The acting employee, the person represented or affected, organizational relationships, and permitted access/actions. |
| Service | An internal business capability with applicability conditions, required information, permitted actions, and completion criteria. |
| Service request | A goal and constraints expressed at a particular time; it may need clarification or involve multiple services. |
| Conversation | Interaction used to express, clarify, confirm, and explain work. |
| Service case | The continuing handling record for a concrete need, including goals, progress, external business references, and unresolved issues. |
| Handling plan | The proposed actions, dependencies, constraints, and verification approach; it can change as evidence changes. |
| Execution action and observation | An actual attempted operation and the evidence returned by a tool or business system. |
| Knowledge and memory | Knowledge supplies domain guidance; memory retains selected information for justified reuse in later tasks. |
| Business facts and rules | Authoritative identity, resource, approval, and handling facts, plus constraints on valid operations and changes. |

The relationships are:

- One conversation may address multiple cases; one case may span conversations.
- One case may use several services and produce multiple external business records.
- Plans can change while already observed execution results remain traceable.
- Memory has provenance and validity requirements and is checked against current
  authoritative facts when used.
- Confirmation of proposed content and business approval carry different authority.
- A case's handling state, a conversation's context, and an external business
  record's state have separate meanings and lifetimes.

## Logical Module Responsibilities

Modules below express responsibilities. Their eventual package, class, process,
or service boundaries will be chosen after requirements and logical design review.

| Module | Responsibility | Boundary |
| --- | --- | --- |
| Interaction and conversation management | Receive needs, present clarification/plans/confirmation/outcomes, and maintain interaction continuity. | Associate interaction with the correct cases; do not grant business authority. |
| Need understanding and service routing | Interpret goals and constraints, identify information gaps, and match available services. | Clarify or hand off when the need cannot be reliably resolved. |
| Service capability management | Describe supported services, applicability, required information, available actions, and completion criteria. | Supply capability evidence to routing and planning. |
| Knowledge, memory, and context management | Retrieve relevant knowledge/history, select current context, and manage provenance, freshness, access, and input budget. | Preserve differences in source and authority. |
| Analysis and task planning | Develop approaches, identify dependencies and confirmation points, and revise plans using evidence. | Stay within business rules and available capabilities. |
| Case and workflow coordination | Maintain progress and coordinate actions, waits, handoffs, and resumption. | Preserve prior execution evidence and prevent inappropriate repeated actions. |
| Tool and business integration | Connect to business systems, execute explicit operations, and return evidence. | Distinguish success, failure, and uncertain outcomes. |
| Identity, authorization, and confirmation governance | Check access/action scope and whether confirmation covers the current action. | Enforce restrictions at relevant information-access and execution boundaries. |
| Observability, evaluation, and operational controls | Record behavior, diagnose failures, assess outcomes, and manage budgets, deadlines, cancellation, and concurrency. | Control observation overhead and exposure of business information. |

## Information Flow

The overall flow is:

Employee expression -> need understanding and service routing -> information
acquisition and analysis -> handling plan -> authorization and confirmation ->
execution and case progression -> outcome verification -> response or continued
handling.

| Boundary | Information carried |
| --- | --- |
| Understanding | Goal, objects, constraints, authority context, and unresolved questions. |
| Information acquisition | Knowledge and business facts with source, time, applicability, and access context. |
| Planning | Proposed approach, dependencies, uncertainty, confirmation needs, and verification conditions. |
| Authorization and confirmation | Whether the actor may proceed and whether the current action is covered. |
| Execution | Actual observations and references to external business records. |
| Verification | Evidence-backed completed, failed, unknown, or pending conclusions. |
| Continued handling | Necessary progress and unresolved work for a later interaction or external event. |

Feedback paths include clarification when information is missing, replanning when
conditions change, bounded correction or handoff after failure, reconciliation
of uncertain outcomes, and waiting for external work. Authorization and access
checks apply throughout; the confirmation step does not defer earlier access
control. Resource limits and observation also span the flow.

## Extension Approach

| Extension | What varies | What should be reused |
| --- | --- | --- |
| New internal service | Applicability, required information, business rules, actions, and completion criteria. | Interaction, routing, case handling, execution controls, and observation. |
| New knowledge source | Source access, update behavior, retrieval, and freshness. | Context selection, attribution, and evidence use. |
| New business system | Supported operations, authority requirements, result interpretation, and failure semantics. | Tool execution, confirmation, recovery, and tracing. |
| New handling strategy | Analysis, planning, or verification for a class of needs. | Case management and bounded execution. |
| New interaction channel | Request presentation, identity context, and response delivery. | Business capabilities and continuing case records. |

Use contrasting services to validate shared abstractions. Stable common behavior
belongs in reusable mechanisms; service-specific differences stay with the
service. Introduce configuration only where variation can be expressed clearly.
A generic workflow engine or plugin framework is not a prerequisite.

## Relationship to the Existing Harness

The enterprise application owns business meaning and continued handling. The
Harness owns controlled execution of one Agent run. External knowledge and
business systems provide guidance and authoritative facts.

| Existing foundation | Intended reuse | Application capability still needed |
| --- | --- | --- |
| Model adapters, execution loop, streaming | Support understanding, analysis, and tool interaction. | Service recognition, handling plans, and business completion judgments. |
| Registry, validation, sync/async dispatch, MCP | Execute explicit operations. | Business adapters and their outcome semantics. |
| Permission callbacks, console confirmation, run budgets | Provide execution-control integration points. | Enterprise identity, organizational scope, and business authorization. |
| Context estimates, compaction, explicit instruction loading | Bound input and organize a run's context. | Retrieval, memory policy, and information-authority decisions. |
| Conversation history and completed-session storage | Support basic conversation continuity. | In-progress cases, external waits, and durable resumption. |
| Retry, cancellation, optional tool recovery | Handle bounded execution failure and local cleanup. | Business idempotency, partial completion, and external outcome reconciliation. |
| Events, usage, JSONL, offline correctness tests | Supply diagnosis and correctness evidence. | Business-effectiveness evaluation, service-level observation, and capacity evidence. |

RunState belongs to one invocation. A service case can span runs and external
waits, so runtime bookkeeping must not become the authoritative case record.
The current duplicate guard is per run; it is not durable exactly-once execution.
Async execution does not itself establish enterprise service capacity or isolation.

Compose the application with the existing runtime before changing foundation
abstractions. Any foundation change must be justified by a reviewed need.
[Runtime Architecture](architecture.md) and [Agent Contracts](schemas.md) remain
the sources for implemented behavior; this draft describes the target.

## Architecture Review Criteria

- Different employee responsibilities share an entry point while preserving authority.
- Different services reuse common capabilities while retaining their business rules.
- Conversations, cases, run observations, and external records remain correctly linked.
- New evidence can change a plan without erasing execution history.
- Model output cannot bypass authorization, confirmation, or business constraints.
- Conclusions expose their basis, actual outcome, uncertainty, and outstanding work.
- Verification can distinguish understanding, retrieval, planning, execution, and
  infrastructure failures.

Quality goals include correctness, grounded outcomes, access isolation,
recoverability, modularity, and bounded operation. Numerical quality, latency,
capacity, and cost targets require agreed workloads and evidence; none are
invented at this draft stage.

## Planning Boundaries and Open Decisions

The learner leads requirements analysis, logical design, tradeoffs, and acceptance.
The AI Agent owns development, testing, fixes, and documentation once a confirmed
design is assigned for implementation. Each module follows the engineering loop;
complete observable behaviors provide delivery and integration evidence. This
agreement supersedes the earlier manual-coding default and does not begin feature
development. The detailed responsibility model lives in
[the learning plan](../tasks/plan.md#workplace-practice-method).

Next review the top-level requirements and logical architecture, then decide the
first observable training slice. Weekly availability and interview timing remain
unknown; progress uses evidence-based gates rather than calendar commitments.

Open decisions include service scope, authoritative information ownership,
representative cases, quality targets, implementation boundaries, and justified
memory use. Concrete business workflows, API signatures, database schemas,
vendors, and deployment choices are deferred.

Evaluation is a target responsibility, but P13 remains paused until explicitly
resumed. This document does not authorize implementation, live model calls,
external business actions, or Git commits. Training status and sequencing belong
in [the task checklist](../tasks/todo.md); working agreements belong in
[the learning plan](../tasks/plan.md).
