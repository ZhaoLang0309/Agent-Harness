# Enterprise Internal Service Assistant: Requirements and Architecture Draft

Scheduling update, 2026-10-29: this enterprise reference remains long-term design
background. Deliver the [basic UI Agent](ui-agent-baseline.md) first; then select
one concrete enterprise enhancement. Prior accepted reference reviews remain
complete, but do not require enterprise workflows or RAG before the UI baseline.

Current role, 2026-10-28: reference application for the
[enterprise general-purpose Harness](enterprise-harness.md). The confirmed
product includes Layer 1 integrated runtime/RAG/context/memory/workflow/governance,
Layer 2 optional functional/business plugins, and Layer 3 enterprise adaptation.
Layer 1 has highest priority. This application's business scope and examples do
not limit the reusable core or require a full enterprise platform implementation.

Status: top-level discussion draft, recorded on 2026-10-27. This document describes
the target application and its logical boundaries. It does not claim these
enterprise capabilities are implemented. Detailed workflows, API contracts,
database design, deployment topology, and technology selection remain open.

The [E1 requirements baseline](e1-requirements-review.md) was accepted by the
learner on 2026-10-28. It owns capability-led user value, inputs, expected results,
and accepted observable criteria. This document retains scope decisions and the
architecture overview. The learner accepted the E2 logical design on 2026-10-28.
The overview tables below are introductory; the E2 baseline owns the reviewed
logical boundaries. Neither document claims implemented enterprise capabilities.

The accepted [E2 logical architecture baseline](e2-logical-architecture.md) defines
module responsibilities, information ownership, collaboration boundaries, and an
illustrative complete task. E3 slice planning is deferred behind the UI baseline; the example
does not select one or authorize development.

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

## E1 Scope Decisions

Confirmed during requirements discussion on 2026-10-27:

- Focus on internal service handling and collaboration around those services.
- Needs can be self-initiated or assigned by another employee. Collaboration can
  occur with either origin; these are not separate permission models.
- Handling includes finding the appropriate service, understanding rules,
  identifying required information/materials and human steps, and using authorized
  business operations to initiate and track work.
- Collaboration includes following progress and retaining traceable requirements,
  changes, actions, and outcomes to support responsibility review. Recording
  evidence does not itself establish fault or guarantee that disputes disappear.
- A task can require work by another organizational responsibility or department
  before a specific employee is known. The assistant identifies the relevant
  responsibility, suggests candidates using available enterprise information,
  and lets the initiating employee confirm whom to ask. The candidate is not
  assumed to be a single predetermined person.
- When the selected employee receives the collaboration request, it becomes work
  to be handled in that employee's assistant context, reusing the same need
  understanding and service-handling capabilities. The initiating side also needs
  progress visibility and traceable handoff. Task hierarchy is a business concept;
  recursion/cycle handling and technical multi-agent implementation are not
  specified at this stage.
- The assistant may submit on an employee's behalf once authorized. Enterprise
  regulations, responsibility definitions, and workflow platforms supply the
  governing rules and allowed operations; the product exposes these to the
  assistant to advance work. Candidate recommendation, participant selection,
  acting-on-behalf authority, and business approval retain different meanings.
  Model inference alone is not a grant of authority.
- Work is organized as a task tree. Each node represents part of the work and
  its responsible employee. A completed leaf or subtree does not itself establish
  completion of the whole tree or satisfaction of an ancestor's criteria.
- Acceptance depends on task category. Where fixed review tools or test code
  provide the required acceptance check, the assistant can invoke them when the
  responsible employee submits the result. Otherwise, the assistant notifies the
  parent node's responsible employee for human acceptance. Submission, checking,
  and accepted completion remain distinguishable business facts, with evidence
  retained for review. Root tasks follow the same principle: task category and
  existing enterprise workflows determine the acceptance method and reviewer.
  Tools perform applicable automatic acceptance; otherwise, the assistant notifies
  the rule-designated responsible person. Reviewer selection is not hardcoded in
  the Agent, and a root task does not require a parent to establish its reviewer.
- When acceptance fails or a submission is returned, the assistant explains the
  reason to the current responsible employee and helps them correct and resubmit
  the work. If an acceptance tool is unavailable, that is neither acceptance nor
  rejection: preserve current progress and notify the responsible person or route
  to human handling according to enterprise rules. Correction, escalation, and
  notification policies belong to enterprise workflows, not hardcoded Agent logic.
- If a selected employee declines, does not respond within the enterprise-defined
  period, or is not responsible for the work, the assistant explains the situation
  and follows enterprise workflows for reminders, alternative recommendations,
  or escalation. Automatic reassignment requires explicit workflow authority;
  otherwise, the initiator confirms the change. Preserve handoff records and
  existing progress. These policies are not hardcoded in the Agent.
- If governing rules are missing, conflicting, or unavailable, pause affected
  operations, preserve progress, explain the missing or conflicting basis, and
  request a decision from an authorized responsible person. Work with a clear
  governing basis that is unaffected may continue. The Agent must not invent
  rules or expand its authority to resolve the uncertainty.
- Task relationships do not grant unrestricted information access. Progress,
  materials, personal information, and subtree details remain subject to existing
  enterprise access rules. Delegation or reporting relationships do not allow the
  Agent to expand visibility.
- Enterprise institutions are external constraints, not a policy-design workstream
  for this product. Requirements analysis focuses on how the assistant proactively
  and reactively helps employees work more efficiently within those institutions.
  Detailed enterprise rules are supplied by the organization rather than designed
  exhaustively during E1.
- General report writing, research/analysis assignments, and other open-ended
  content-production work are outside the current scope. Supporting those would
  require additional domain capabilities beyond the runtime foundation.

This scope still allows explanations and evidence-based analysis needed to handle
a service. It does not select a detailed service workflow. The source of authority
and initiator-confirmed participant selection are now established at the business
level; individual enterprise rules are not reinvented here. Task hierarchy and
category-based acceptance are also established, including rule-designated root
reviewers. Acceptance correction and unavailable-tool handling are established.
Collaboration exceptions follow enterprise workflows, with explicit authority for
automatic reassignment and retained handoff evidence. Rule uncertainty pauses
affected operations pending authorized adjudication while unaffected work with a
clear governing basis may continue. Information visibility follows existing access
rules independently of task relationships. E1 was accepted on 2026-10-28 through
the six-capability requirements baseline. E2 logical design was also accepted on
2026-10-28. E3 planning proceeds without reopening enterprise policy details or
authorizing implementation.

## Top-Level Functional Requirements

| Capability | Requirement |
| --- | --- |
| Need understanding | Identify the goal, objects, constraints, ambiguity, missing information, and changes in intent. |
| Service discovery and routing | Determine which services and organizational responsibilities can handle the need, recommend candidate participants where needed, and obtain the initiator's selection. |
| Information acquisition | Obtain applicable knowledge, business facts, and relevant history with source, scope, and freshness information. |
| Analysis and planning | Propose a handling approach, action dependencies, confirmation needs, and verification conditions. |
| Case progression | Coordinate hierarchical tasks with responsible employees, clarification, waits, handoff, interruption, and resumption. |
| Outcome verification | Apply task-category acceptance using fixed review/test tools or parent-owner human review; distinguish submission, verification, and accepted completion without treating subtree completion as whole-task completion. |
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
| Task tree and node | A hierarchy of work parts with responsible employees; each node's acceptance follows its task category and does not automatically establish ancestor completion. |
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

Next review UI1 scope and client form, then deliver a basic UI Agent before
resuming a concrete enterprise enhancement. Weekly availability and interview timing remain
unknown; progress uses evidence-based gates rather than calendar commitments.

Open decisions include the specific service boundaries within the confirmed scope, authoritative information ownership,
representative cases, quality targets, implementation boundaries, and justified
memory use. Concrete business workflows, API signatures, database schemas,
vendors, and deployment choices are deferred.

Evaluation is a target responsibility, but P13 remains paused until explicitly
resumed. This document does not authorize implementation, live model calls,
external business actions, or Git commits. Training status and sequencing belong
in [the task checklist](../tasks/todo.md); working agreements belong in
[the learning plan](../tasks/plan.md).
