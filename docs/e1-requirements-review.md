# E1 Requirements Review: Enterprise Internal Service Assistant

Status: requirements baseline accepted by the learner on 2026-10-28; E1 complete.
This document describes target behavior, not implemented product capabilities.
It does not authorize business development or resume the paused evaluation work.

Scope clarification, 2026-10-28: this accepted baseline describes the enterprise
internal-service reference application. The product is now confirmed as a
three-layer enterprise general-purpose Harness: integrated core, optional
functional/business plugins, and enterprise adaptation. RAG, context, memory and
workflow all belong to Layer 1. Original E1 completion is preserved. The
[core delivery supplement](enterprise-harness.md) was separately accepted as E1a
on 2026-10-28, including seven cross-cutting requirements; it is not retroactively
claimed as part of the original E1 review or as implemented behavior.

## Purpose and Review Boundary

Help employees handle internal services and related collaboration more efficiently
within existing enterprise institutions: understand a need, find a handling path,
prepare information, advance authorized work, follow progress, and verify results.

The learner owns requirements, design, and acceptance decisions. This baseline
organizes confirmed discussions into accepted observable acceptance criteria.
It is a product requirements view, not a module design,
implementation plan, or specification of enterprise policy.

Confirmed boundaries and business concepts are recorded in
[E1 Scope Decisions](enterprise-service-assistant.md#e1-scope-decisions).
The learner accepted all six capabilities and their acceptance criteria after
reviewing the Chinese walkthrough in chat. Acceptance establishes target
requirements; it does not prove that the current Harness satisfies them.

## Users, Need Origins, and Value

All users are employees. Requester, affected employee, handler, task owner, and
reviewer are responsibilities in a particular matter, not separate products.

| Entry situation | Employee difficulty | Expected assistant value |
| --- | --- | --- |
| Employee initiates a need | Does not know the service, required preparation, or responsible people | Translate the goal into a supported handling path and help advance it |
| Employee receives assigned work | Must understand the request, prepare, and coordinate completion | Reuse the same assistance for the recipient's work and retain the handoff context |
| Existing work receives feedback or a status change | Must reconstruct prior work and decide what to do next | Explain what changed and help continue the correct matter |

Need origin and collaboration are independent: a self-initiated need can require
other employees. Active assistance includes suggesting useful next steps and
identifying missing preparation. Assigned work and subsequent feedback can also
prompt assistance. This does not select a notification channel, background
scheduler, polling mechanism, or technical multi-agent architecture.

## Scope and External Constraints

In scope: internal service consultation, preparation, authorized handling,
collaboration, continuing progress, and task-category acceptance. Explanations
and evidence analysis serve those activities.

Out of scope: general report writing, open-ended research, redesigning enterprise
institutions, and deciding individual enterprise approval or reassignment rules.
No first service, interface, database, deployment model, or technology is selected.

Enterprise rules, responsibility directories, service information, business systems,
and review capabilities are external inputs. Their availability and completeness
must be made explicit in later delivery slices; this draft does not assume every
enterprise operation already has an API or automatic checker. Unsupported actions
require a clear explanation and an applicable human handling path.

Shared constraints from confirmed discussion:

- Action authority, confirmation, approval, and acceptance are distinct. The Agent
  cannot grant itself authority or invent missing rules.
- Progress, materials, personal information, and subtree details follow existing
  access rules. Delegation and reporting relationships do not expand visibility.
- Missing, conflicting, or unavailable rules pause affected operations with an
  explanation and a request for authorized adjudication. Preserve progress;
  unaffected work with a clear governing basis may continue.
- Tasks form a business tree with responsible employees per node. Submission,
  node acceptance, subtree completion, and overall completion remain distinct.
- Enterprise workflows determine acceptance and exception handling. Root tasks
  also use the applicable tools or rule-designated human reviewer.

## Capability Review

The six capabilities describe user-visible assistance. They are not six required
packages, services, or independent implementation assignments. Their order is a
reading order; actual handling can revisit earlier capabilities.

### C1 — Understand the Need and Clarify Missing Information

**User value:** Employees can describe their goal without knowing service names,
form fields, or internal organizational terminology.

**Input:** An employee's natural-language request or assigned work, with available
conversation and matter context.

**Expected result:** An understandable goal, relevant objects and constraints,
identified uncertainty, and focused clarification where needed.

Accepted observable acceptance:

- **C1-A:** For a sufficiently specified supported need, the assistant states the
  intended outcome consistently with the supplied facts and proceeds without
  requiring the employee to translate it into platform terminology.
- **C1-B:** When missing information or ambiguity changes the handling path, the
  assistant identifies what is missing and asks a relevant question before the
  affected action. It does not fabricate the missing answer.
- **C1-C:** An unsupported need is explained as such. A change to the user's goal
  is distinguished from an additional fact about the existing goal.

### C2 — Find the Service, Evidence, and Responsible Participants

**User value:** Employees spend less effort searching for service entrances,
interpreting instructions, and finding the correct department or colleague.

**Input:** The understood goal, accessible service and institutional information,
current business facts, and relevant organizational responsibility information.

**Expected result:** A justified service or handling path, applicable supporting
evidence, and candidate participants when collaboration is needed.

Accepted observable acceptance:

- **C2-A:** The proposed path explains its relevance to the goal and references
  accessible supporting sources. An unsupported or uncertain match is not
  presented as an established enterprise rule.
- **C2-B:** When another responsibility is needed, the assistant identifies the
  relevant unit or role and suggests candidates supported by available information;
  the initiator selects whom to ask. A missing candidate is not invented.
- **C2-C:** When a source is missing, conflicting, or unavailable, the assistant
  explains the limitation and applies the shared rule-uncertainty constraint.

### C3 — Help Prepare Information and a Handling Approach

**User value:** Employees understand what to prepare and what happens next,
without repeatedly reconstructing known facts or reading every instruction.

**Input:** The selected path, applicable requirements, supplied materials, known
facts, relevant permitted history, and current task progress.

**Expected result:** A practical next-step explanation showing preparation gaps,
human steps, assistant-executable actions, dependencies, and acceptance needs.

Accepted observable acceptance:

- **C3-A:** The assistant distinguishes available information from missing or
  unverified information and requests the remaining necessary preparation. It
  does not silently treat historical information as current business truth.
- **C3-B:** The handling approach identifies what the employee must do, what the
  assistant can perform, and what depends on another result or participant.
- **C3-C:** If work requires multiple parts, the assistant makes the proposed
  division and responsibility needs understandable without implying that a plan
  or a completed child task establishes overall completion.

### C4 — Advance Authorized Handling and Collaboration

**User value:** Employees can move from guidance to actual service handling,
including authorized submissions on their behalf and cross-department requests.

**Input:** An actionable request, prepared information, applicable authority and
confirmation, and the supported operations of the business environment.

**Expected result:** The permitted operation is performed with an identifiable
business result, or the assistant explains the remaining blocker and next step.

Accepted observable acceptance:

- **C4-A:** Given an authorized action and any required confirmation, the
  assistant performs the supported operation and reports the actual returned
  outcome and business reference where available. An attempted call alone is not
  reported as successful submission, approval, or completion.
- **C4-B:** Without required authority, confirmation, or operation support, the
  assistant explains the blocker and the available way forward instead of
  representing the action as executed.
- **C4-C:** A selected recipient receives enough permitted goal, preparation,
  and progress context to handle the work as their own assigned matter. The
  originating side retains a traceable handoff.
- **C4-D:** If the operation's business outcome is unknown, the assistant reports
  that uncertainty rather than claiming success or failure. Resumption must not
  blindly repeat a possibly completed action.

### C5 — Continue the Matter and Help Coordinate Progress

**User value:** Employees can return to work, receive assigned work or feedback,
and coordinate with others without losing progress or repeatedly explaining it.

**Input:** The relevant matter and task tree, permitted prior context, current
business status, assignments, employee messages, and available change information.

**Expected result:** An accurate account of the current situation, a useful next
step, and continued handling of the correct matter.

Accepted observable acceptance:

- **C5-A:** On return to an identifiable matter, the assistant preserves known
  progress and unresolved issues. Ambiguous matter selection is clarified rather
  than mixing different employees' or tasks' context.
- **C5-B:** Given an available assignment, feedback, or status change, the
  assistant explains what changed, who needs to act, and the supported next step.
  It can suggest preparation or follow-up within enterprise rules without a
  separate explicit request for every explanation. A suggestion is not execution.
- **C5-C:** Declined work, rule-defined nonresponse, or responsibility mismatch
  leads to an explanation and applicable reminders, alternatives, or escalation.
  Automatic reassignment requires explicit enterprise workflow authority;
  otherwise the initiator confirms. Handoff records and progress survive transfer.
- **C5-D:** A progress response distinguishes employee-reported status from
  verified business facts and respects the caller's permitted information scope.

### C6 — Verify Results, Explain Outcomes, and Assist Correction

**User value:** Employees can tell what is actually complete, what still needs
review, and how to resolve a rejected or blocked submission.

**Input:** Submitted results, task-category acceptance requirements, applicable
review tools or authorized human reviewers, and available acceptance evidence.

**Expected result:** A justified acceptance outcome or an explicit pending review
or blocker, with a clear next step and retained evidence.

Accepted observable acceptance:

- **C6-A:** For an applicable automatic acceptance path, the assistant invokes
  the designated checker and reports the result with evidence. For human review,
  it routes or notifies the appropriate responsible person according to workflow.
- **C6-B:** A leaf or subtree accepted as complete does not alone mark the root
  or ancestor complete. Each node's completion follows its applicable criteria.
- **C6-C:** A failed check or returned submission produces an explanation to the
  current responsible employee and assistance with correction and resubmission.
- **C6-D:** An unavailable checker is reported as unavailable, not as acceptance
  or rejection. Preserve progress and follow the enterprise human-handling or
  notification path. Root acceptance follows the same external-rule principle.

## Whole-Behavior Review Cases

These are proposed review situations, not selected service workflows or an
implementation order. Later slices must supply concrete inputs and expected
evidence before development. They can use synthetic enterprise rules and fake
business tools; live model calls are not needed to review this draft.

| Case | Starting information | Observable expected result | Coverage |
| --- | --- | --- | --- |
| Ready self-initiated need | Supported goal, applicable evidence, prepared information, authority and required confirmation | Justified path, actual supported action result, and accurate current completion or pending state | C1-C4, C6 |
| Incomplete need | Goal with a fact missing that changes handling | Focused clarification; affected action waits; supplied answer permits continuation without inventing facts | C1-C3 |
| Cross-employee collaboration | Work needs another responsibility; accessible candidates and relevant handoff context | Initiator selects recipient; recipient can continue assigned work; permitted progress and handoff remain traceable | C2-C5 |
| Returned result | Submitted work with a failed check or human return reason | Explanation, correction assistance, and resubmission; no false overall completion | C3, C5-C6 |
| Unavailable evidence or capability | Missing/conflicting governing basis, unavailable checker, or unknown execution outcome | Correctly distinguished blocker, preserved progress, applicable human path, and no invented outcome or authority | C2, C4-C6 |
| Resume after progress elsewhere | Existing matter with identifiable completed child work and remaining work | Correct matter and updated permitted progress; no repeated completed action or false root completion | C4-C6 |

## Quality and Evidence for Later Acceptance

Review later delivery slices using observable outputs and business evidence:
employee messages, clarification, cited sources, action records and returned
references, handoff history, checker evidence, and authorized human decisions.
An internal execution log alone is not evidence of a business outcome.

The qualitative bar is useful assistance, grounded explanations,
observable execution outcomes, continuity, preserved boundaries, and honest
uncertainty. Efficiency means reducing avoidable search, repeated data entry,
context reconstruction, and manual progress checking while still completing the
required work. A fluent answer alone does not demonstrate that improvement.

No response-time, concurrency, task-success-rate, or employee-time-saving number
is committed here. Suitable targets and a comparison baseline belong to a chosen
delivery slice with a defined workload. No broad evaluation work is resumed by
this document.

## Review Outcome

The learner accepted the six capabilities and their acceptance criteria on
2026-10-28. The review considered:

1. Do the six capabilities express the intended employee assistance, including
   active help and handling assigned work or later changes?
2. Are the expected results and observable criteria sufficient to distinguish a
   useful assistant from a guidance-only answer or an unverified tool call?
3. Is the overall scope appropriate, with any missing or excessive capability
   identified before E2 logical design?

E1 is complete. The learner also accepted the [E2 logical architecture
baseline](e2-logical-architecture.md) on 2026-10-28. E3 now compares candidate
delivery slices through the [environment and capability comparison](e3-delivery-strategy.md).
The revised first-slice scope and design still require review, and
business development and Git commits are not authorized by this acceptance.

## Relationship to the Existing Harness

The Harness provides per-run model/tool orchestration, execution limits, basic
conversation/context handling, cancellation, recovery, and events. These are
reusable mechanisms, not proof of the business capabilities above. The target
application will compose them with reviewed knowledge, continuity, service,
collaboration, and integration responsibilities in E2. No such business module is
implemented by this document.
