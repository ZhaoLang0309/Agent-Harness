# E3 Delivery Slice: E4 Service Routing

The first slice is implemented and has passed offline acceptance. The
learner accepted one service per turn with explicit prioritization when
requests cover both supported services.

## First Release

An employee describes an IT need in Chinese. The assistant routes it to one
supported service and provides sourced guidance, asks one focused clarification,
or explains that the need is outside the available service scope. The slice
uses the existing browser conversation and local GDUT knowledge base.

| Supported service | Covered needs | Evidence |
| --- | --- | --- |
| VPN access and troubleshooting | Off-campus access, client and login setup, and documented token recovery | S1 operating guide, S2 first-time token binding guide, S3 local login FAQ |
| Server hosting | Eligibility, application entry and materials, and documented on-site maintenance | P1 hosting policy |

The deployment supplies approved service names, scope descriptions and source
associations. The GDUT entries are the reference configuration for this slice.
The user receives guidance about an application or troubleshooting step. Filing
requests, looking up personal records, checking current approval status, and
executing a handling plan belong to later slices.

## Routing and Clarification

1. **Clear match.** Use the current user goal and relevant clarifications from
   the same conversation. Match the service by the action and its subject.
   Sending a server to a school machine room can indicate hosting even without
   the formal service name. Terms such as “server” or “application” alone are
   insufficient. Restrict the proposed service to the approved catalog.
2. **Missing discriminator.** If a missing detail changes the service or the
   applicable guidance, ask one focused question about that detail. When two
   services coexist in a request, list the two detected services and ask which
   to address first. Wait for the user's choice before giving either procedure.
   Then handle only the chosen service. If the service is
   clear but the login method changes the procedure, retain the service and ask
   about the login method. Use the answer to resolve the same request; preserve
   facts the user already supplied.
3. **Outside scope.** For a clearly unsupported service or operation, disclose
   the current boundary. Keep an unsupported operation distinct from a known
   service with an unanswered policy question. A request for an approval status
   exceeds the available operations; a question about published approval timing
   remains a hosting question.
4. **Grounded handoff.** For a matched question, use the existing retrieval and
   citation validation flow. Catalog entries establish available service scope.
   Current knowledge sources establish procedural claims. Retrieval rank alone
   cannot establish a route. If the sources omit a requested fact, return an
   evidence gap. If retrieval fails, report temporary unavailability.

## Integration

- **Catalog input.** Enable routing through an explicit service catalog at Web
  startup. Each entry provides a stable service ID, display name, description
  of supported guidance, and allowed source IDs. Validate unique IDs and source
  references against the selected knowledge bundle. Return a clear startup
  error for an invalid catalog. Deployments without a configured catalog keep
  their existing conversation path.
- **Router input and output.** A request contains the current user message, the
  catalog, and at most one unresolved request from the same conversation. The
  router proposes one of `matched`, `needs_clarification`, or
  `out_of_scope`, along with validated catalog IDs and a reason. A match
  requires exactly one service ID. The two-service priority question requires
  exactly two distinct supported IDs. An unsupported operation may carry a
  known service ID. Invalid output is a routing failure.
- **Clarification state.** Save the pending request and allowed choices in that
  conversation. A reply selecting one of the offered services resolves the
  pending request for that service only. A clear new request replaces the
  pending request. If the reply still lacks a decisive fact, keep the request
  pending. Pass the original goal and the user's clarification as transient
  context. Preserve each original message in the conversation record.
- **Knowledge handoff.** Only a match enters `run_knowledge_turn`. Pass the
  validated service's source scope and the resolved request. Limit both fresh
  and reused evidence to that scope before context packing, and keep the
  existing citation and revision checks. A matched evidence gap and a retrieval
  failure both retain the selected service. Clarification and out-of-scope
  replies are rendered from the routing result without a knowledge lookup.
- **Execution and transport.** Reuse the current run endpoint, run lifecycle,
  and session response. Persist routing as optional turn metadata, including
  on failed retrieval turns. Store route-only replies in the conversation
  without requiring a fabricated grounded answer. Older sessions load
  without routing metadata. If a model call is used for routing, account for
  it in the current run limits and metrics, propagate cancellation, and spend
  the remaining budget on the knowledge handoff.

| File | Responsibility |
| --- | --- |
| `src/agent_harness/service_routing.py` and `examples/gdut-service-catalog.json` | Typed catalog and routing decision, decision validation, and the GDUT service definitions. |
| `src/agent_harness/web/__main__.py`, `web/controller.py`, `web/knowledge.py` | Load the catalog, coordinate routing and knowledge execution, and save/restore optional routing state. |
| `src/agent_harness/rag/agent.py`, `rag/conversation.py`, and the retrieval preparation path | Forward the resolved request and source scope; enforce the scope for fresh and reused evidence. |
| `src/agent_harness/web/static/knowledge-view.js` | Display the selected service, priority question, or scope outcome in the existing conversation. |
| `tests/test_service_routing.py`, `tests/test_web_knowledge.py`, `tests/browser_service_routing.cjs` | Validate the contract, exercise the controller and persisted sessions, and run the browser acceptance sequence. |

## Acceptance Cases

| ID | User input | Observable result |
| --- | --- | --- |
| SR-01 | 教职工在手机上怎么配置学校 VPN？ | Routes to VPN and explains aTrust and the CAS login path with S1 section 3. |
| SR-02 | 我们部门要把一台服务器放到学校机房，申请表里人员和设备要填什么？ | Routes to hosting from the described goal. Covers both personnel and equipment requirements, citing P1 clauses 5 and 6. |
| SR-03 | 我想办一下学校的网络服务。 | Asks whether the user wants off-campus access or wants to host a server, without choosing either procedure. If the user replies “我想在校外看图书馆电子资源”, resolves the request to VPN and cites S1 section 1 for supported browser access. |
| SR-04 | 我的学校 VPN 登录失败，怎么处理？ | Retains the VPN route and asks whether the user chose CAS or local password login. If the user replies “本地密码，提示账号密码错误”, uses S3 question 1 to explain the documented reset route. |
| SR-05 | 我要报销出差费用，从哪里提交？ | Explains that reimbursement is outside the available services and gives no fabricated entry point. |
| SR-06 | 我的服务器托管申请审批过了吗？ | Identifies hosting as the topic and says that the current approval status cannot be checked. Gives no approval outcome. |
| SR-07 | 服务器托管审批需要几个工作日？ | Routes to hosting and explains that the available material gives no approval duration. Gives no deadline. |
| SR-08 | 帮我看看学校 VPN 怎么配置，也告诉我服务器托管要准备什么。 | Asks which of VPN and hosting to handle first. No retrieval or procedure is presented before the choice. After “先办服务器托管”, gives only hosting guidance and cites P1. |

## Offline Acceptance Entry Points

1. Run `python -m unittest discover -s tests -p 'test_service_routing.py'`
   for decisions, catalog validation, and pending-request transitions.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'`
   through the existing controller with a scripted router/answer model and
   local knowledge. Assert route and reply for SR-01 through SR-08, no retrieval
   while awaiting a choice or handling an out-of-scope request, citation scope
   for both fresh search and reuse, and unchanged selection on a simulated
   retrieval outage. Verify session reload, cancellation, budget accounting,
   and legacy sessions.
3. Run `node tests/browser_service_routing.cjs <launch-log>` against a
   temporary offline Web instance. Submit both needs, reload while the
   priority question is pending, choose hosting, and verify the service
   label, hosting-only guidance, and source cards. Exercise the outside-scope
   response and run the existing knowledge browser regression.

Enable the reference catalog with the offline demo.

```sh
python -m agent_harness.web --demo \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json
```

The demo scripts the documented GDUT requests and uses actual local retrieval.
With a configured live provider, the router uses one model step from the same
run budget before handing a matched request to knowledge lookup. The hybrid
pipeline filters the candidate union by source before reranking and packing;
its retrieval routes still use the existing candidate windows.

## Acceptance Result

All 860 offline tests passed. SR-01 through SR-08 passed in headless Chrome
with the local GDUT corpus on both the lexical and BGE retrieval paths. The
browser checks cover quoted sources, the evidence-gap result, and selecting
one service after reload. The existing knowledge browser regression also
passed. Controller tests cover safe cancellation during routing, route
persistence on retrieval failure, and rejection of out-of-scope cached
evidence. Routing and answer decisions in this acceptance used scripted
responses. Live-model effectiveness remains unmeasured.
