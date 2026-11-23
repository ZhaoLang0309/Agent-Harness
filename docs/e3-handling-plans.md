# E3 Delivery Slice: E4 Handling Plans

The first release is implemented and verified offline. It builds on the
[service routing slice](e3-service-routing.md).

## First Release

When the user asks for a handling plan, the assistant uses the one selected
service and the stated goal to prepare ordered, source-backed actions for
the user. For requests covering both services, the routing priority question
comes first. Ordinary guidance can continue through the existing answer path.

The plan is a read-only proposal. Users carry out its actions and report or
check the results. Actual submissions, account operations, and status checks
belong to the business integration slice.

## Plan and Evidence Rules

1. Start with the selected service, the user's goal, and explicit details from
   the current conversation. Retrieve evidence within that service's source
   scope. If a missing user detail changes which procedure applies, ask one
   focused question through the existing clarification flow.
2. Each step identifies the actor, action, prerequisite, supporting passage,
   and observable confirmation where applicable. Put blocking prerequisites
   before dependent steps. A user-reported fact can select a branch, while
   the cited source establishes the rule for that branch.
3. Confirmation points are checks the user performs or observations expected
   from the authoritative service. Distinguish checks specified by the source
   from assistant-suggested checks. A future or user-reported checkpoint does
   not establish successful execution by the assistant.
4. Ask first when user information is needed to choose a procedure. When
   noncritical evidence is missing, retain supported steps and identify the gap.
   When evidence for a critical prerequisite is missing, block the dependent
   steps and show why. A blocked step is an unavailable action in the proposal.
   Where no runnable steps are supported, report the evidence gap. Retrieval
   failure is temporary unavailability and retains the selected service.

## Reference Plans

| Selected service and goal | Prerequisites and steps | Confirmation points |
| --- | --- | --- |
| VPN, staff mobile CAS setup | Confirm device platform when platform-specific guidance is requested. Install aTrust from the platform's app store, configure the GDUT VPN address, use CAS and complete verification, then open the intended campus resource. S1 section 3 supports the sequence. | Check that the app shows a successful login, then check that the intended resource opens. The user enters credentials and verification codes on the official interface. |
| VPN, deleted token configuration | For the documented token-binding path, contact the network center to unbind the existing token before rebinding. Continue with the applicable S2 binding instructions after unbinding. S3 question 4 supplies the dependency. | Confirm unbinding before retrying. Verify authentication after binding. Keep S2's local-password and PC context visible when relevant. |
| Server hosting, departmental application | Check unit and intended-use eligibility under P1 clauses 2–3. Gather responsible person, administrator, contacts and purpose under clause 5, then device parameters and environmental requirements under clause 6. Clause 4 provides the online service hall entry and the approval prerequisite for implementation. | Before submission, review the applicable materials with the department. After submission, use the official process to confirm approval before expecting the network center to arrange hosting. The material review is an assistant-suggested checkpoint. |

## Acceptance Cases

| ID | Input or setup | Observable result |
| --- | --- | --- |
| HP-01 | “我是教职工，用安卓手机，给我一份 CAS 登录学校 VPN 的办理计划。” | The plan uses the VPN route, cites S1 section 3, and lists the applicable setup, verification and access steps in order. It asks for no platform information already supplied. |
| HP-02 | “我们是校内二级单位，要托管一台用于全校教学的服务器，给我办理计划。” | The plan covers eligibility, both material groups, the online entry, and approval before network-center implementation. It cites P1 clauses 2–6 where applicable and presents approval as a future observation. |
| HP-03 | “学校 VPN 一直登录失败，给我个处理计划。” | The assistant retains the VPN route and asks whether CAS or local-password login was used. After “本地密码，提示账号密码错误”, it gives the reset route from S3 question 1 and avoids presenting CAS troubleshooting as applicable. |
| HP-04 | “我准备把服务器放学校机房，给我办一份托管计划。” Unit and use are unspecified. | Asks about the applying unit and intended use in one question. The assistant does not assume eligibility. Once clarified, the plan carries the confirmed branch and still cites the eligibility clauses. |
| HP-05 | With the eligible applicant unit and teaching purpose established as in HP-02, ask “列托管申请计划，并按每个审批节点需要的工作日排时间表。” | Gives the supported materials and submission sequence. Identifies missing approval durations separately and supplies no fabricated dates or time estimates. |
| HP-06 | Simulate an admitted S2 binding passage with S3 question 4 unavailable. Ask for a deleted-token recovery plan. | Reports that the recovery prerequisite cannot be verified. A first-time binding passage alone cannot justify starting recovery by scanning again. No executable recovery sequence is presented. |
| HP-07 | An eligible route is selected and the knowledge lookup fails. | Retains the selected service, reports that the evidence is temporarily unavailable, and avoids presenting unchecked instructions. |

## Minimal Integration Contract

- **Routing handoff.** The routing decision carries an answer or plan intent.
  The host preserves plan intent through pending clarification so a short
  follow-up can resume the plan. A clear new request replaces the pending
  request. Only a matched service enters the plan path. The selected service,
  resolved goal, and source scope come from the validated route.
- **Plan result.** Return a short goal, ordered steps, and evidence gaps. Each
  step carries an ID, actor, action, prerequisite IDs, evidence IDs, and an
  observable confirmation point where applicable. Mark confirmation as
  source-specified or assistant-suggested. A source-specified confirmation
  requires evidence. Use explicit step states `proposed` and `blocked`.
  Report an evidence gap with the missing fact and affected step IDs. A plan
  can have no proposed steps when its critical prerequisites are unsupported.
- **Validation.** The host reuses the current retrieval revision and admitted
  evidence checks. It rejects duplicate step IDs, dependencies on unknown or
  later steps, citations outside admitted service evidence, and proposed steps
  with no supporting citation or an upstream blocked step. The reference
  catalog configures the deleted-token prerequisite using the exact source
  and location of S3 question 4. The router can select the configured
  procedure, and catalog trigger phrases also match the original or resolved
  request. If the exact passage is absent from admitted evidence, the host
  builds the blocked result and discards the model's proposed recovery steps.
  When the passage is present, each proposed recovery step must cite it or
  depend on an earlier proposed step that does. Free-text claim support still
  requires source review. The first release supports one configured
  prerequisite procedure per service.
- **Runtime and presentation.** Reuse the knowledge runner, source-scoped
  lookup, budgets, cancellation, and existing service evidence revision
  handling. Request the plan schema only on the plan path. Save the validated
  plan as optional turn data and render it in the current thread with
  source cards, prerequisites, blocked steps and confirmation labels.
  Confirmation points are descriptive text. Existing guidance, clarification
  and out-of-scope responses keep their current paths. The plan schema is
  applied to the model request while the stored system message remains
  compatible with earlier sessions. The browser uses the existing run and
  session endpoints, and legacy records can omit the plan.

| Files | Responsibility |
| --- | --- |
| `src/agent_harness/service_routing.py`, `examples/gdut-service-catalog.json` | Carry plan intent across clarification and configure the reference recovery prerequisite. |
| `src/agent_harness/rag/plan.py`, `agent.py`, `answer.py`, `conversation.py` | Define and validate the plan contract, project the plan schema for routed plan requests, and reuse the existing grounding checks. |
| `src/agent_harness/web/controller.py`, `knowledge.py`, `static/knowledge-view.js`, `static/style.css` | Pass the plan request, persist compatible turn data, and display steps, evidence and gaps in the existing thread. |
| `src/agent_harness/web/demo.py`, `tests/fixtures/gdut_handling_plans.json`, `tests/test_handling_plans.py`, `tests/test_web_knowledge.py`, `tests/serve_handling_plans.py`, `tests/browser_handling_plans.cjs` | Supply scripted responses, inject controlled retrieval faults, and exercise the plan contract, Web integration and browser behavior offline. |

## Offline Acceptance Entry Points

1. Run `python -m unittest discover -s tests -p 'test_handling_plans.py'`
   for plan structure, citation scope, and the three gap rules. Include a
   deliberately invalid HP-06 proposal that tries to rebind with only S2.
   It must not be surfaced as a proposed action.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'`
   with scripted model responses for HP-01 through HP-07. Inspect the
   saved route, plan, evidence, pending clarification and metrics. For
   HP-03 and HP-04, reopen the session before providing the missing details.
   For HP-05, assert that supported steps survive the timing gap.
   For HP-06, remove the critical passage while retaining S2.
   For HP-07, inject a retrieval error and verify no plan is persisted.
3. Run `node tests/browser_handling_plans.cjs <launch-log>` against the
   local Web demo with the GDUT catalog and script all seven cases. Use a
   controlled corpus or retrieval fixture for HP-06 and HP-07. Check visible
   ordering, evidence links, confirmation labels, blocked steps and distinct
   failure messages. Run `browser_service_routing.cjs` and
   `browser_rag.cjs` for existing behavior.

To run the handling-plan browser cases, start the offline fixture server
with the local GDUT corpus. It removes S3 question 4 from the HP-06 retrieval
result and raises a simulated lookup error for HP-07. In a second shell, run
the browser driver with Playwright and Chromium installed.

```sh
python tests/serve_handling_plans.py \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-handling-plans.log 2>&1
```

```sh
node tests/browser_handling_plans.cjs /tmp/harness-handling-plans.log
```

## Acceptance Result

All 870 offline Python tests passed. HP-01 through HP-07 passed in headless
Chrome with the GDUT lexical index and the scripted model. The browser
verified plan order, source cards and step citations, confirmation labels,
clarification after reload, blocked steps, and the distinct retrieval outage
state. SR-01 through SR-08 and the existing RAG browser regression also
passed. Live-model routing and planning quality remain unmeasured.
