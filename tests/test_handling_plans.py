import json
import unittest
from pathlib import Path

from agent_harness.rag.answer import AnswerValidationError
from agent_harness.rag.context import pack_evidence
from agent_harness.rag.conversation import KnowledgeAttempt
from agent_harness.rag.plan import validate_final_plan
from agent_harness.rag.schema import Evidence, Hit
from agent_harness.service_routing import ServiceCatalog, validate_route


CATALOG = Path(__file__).resolve().parents[1] / "examples" / "gdut-service-catalog.json"
BINDING = "E0000000000000001"
PREREQUISITE = "E0000000000000002"


def unit(identifier, source, location):
    return Evidence(id=identifier, source_id=source, location=location, text="Source passage",
                    title="VPN documentation", url="https://example.org/", version="test")


def step(identifier, *, requires=(), evidence=(BINDING,), status="proposed"):
    return dict(id=identifier, actor="用户", action="按指引绑定令牌。", prerequisite_ids=requires,
                evidence_ids=evidence, status=status, checkpoint=None)


class HandlingPlanTests(unittest.TestCase):
    def setUp(self):
        self.service = ServiceCatalog.model_validate_json(CATALOG.read_bytes()).by_id("vpn")
        self.binding = unit(BINDING, "S2", "Full procedure")
        self.prerequisite = unit(PREREQUISITE, "S3", "四、误删令牌配置")

    def validate(self, steps, *, admitted=None, guarded=False, gaps=()):
        admitted = (self.binding,) if admitted is None else admitted
        context = pack_evidence(tuple(Hit(item, 1.0) for item in admitted), max_reference_tokens=4000)
        attempt = KnowledgeAttempt(None, "required", None, evidence=context, attempted=True,
                                   source_ids=frozenset(self.service.sources))
        rule = self.service.prerequisites[0] if guarded else None
        return validate_final_plan(json.dumps(dict(goal="令牌办理", steps=steps, gaps=gaps)), attempt, rule)

    def test_hp06_overrides_unsafe_proposals_when_only_binding_is_admitted(self):
        plan, answer = self.validate([step("bind")], guarded=True)
        self.assertEqual([item.status for item in plan.steps], ["blocked"])
        self.assertNotIn("按指引绑定令牌", plan.display())
        self.assertEqual(answer.status, "insufficient_evidence")

    def test_guard_requires_cited_prerequisite_on_each_proposed_path(self):
        with self.assertRaises(AnswerValidationError):
            self.validate([step("bind")], admitted=(self.binding, self.prerequisite), guarded=True)
        plan, _ = self.validate(
            [step("unbind", evidence=(PREREQUISITE,)), step("bind", requires=("unbind",))],
            admitted=(self.binding, self.prerequisite), guarded=True)
        self.assertEqual([item.id for item in plan.steps], ["unbind", "bind"])

    def test_guard_rejects_another_passage_from_the_required_source(self):
        wrong = unit(PREREQUISITE, "S3", "五、令牌出现多组口令密码")
        plan, _ = self.validate([step("bind")], admitted=(self.binding, wrong), guarded=True)
        self.assertEqual(plan.steps[0].status, "blocked")

    def test_rejects_forward_duplicate_or_blocked_dependencies(self):
        for steps in (
            [step("bind", requires=("next",)), step("next")],
            [step("bind"), step("bind")],
            [step("first", evidence=(), status="blocked"), step("bind", requires=("first",))],
        ):
            with self.subTest(steps=steps), self.assertRaises(AnswerValidationError):
                self.validate(steps, gaps=[dict(detail="Missing first step.", affected_step_ids=["first"])])

    def test_hp05_preserves_supported_steps_with_noncritical_gap(self):
        plan, answer = self.validate([step("bind")], gaps=[dict(detail="Timing is unknown.", affected_step_ids=[])])
        self.assertEqual(answer.citations, [BINDING])
        self.assertEqual(len(plan.steps), 1)
        self.assertEqual(len(plan.gaps), 1)

    def test_rejects_evidence_from_another_service_even_if_admitted(self):
        with self.assertRaises(AnswerValidationError):
            self.validate([step("bind")], admitted=(unit(BINDING, "P1", "第五条"),))

    def test_rejects_unstructured_citations_in_plan_text(self):
        draft = step("bind")
        draft["action"] += f" [{PREREQUISITE}]"
        with self.assertRaises(AnswerValidationError):
            self.validate([draft])

    def test_catalog_guard_applies_to_raw_request_even_if_router_omits_it(self):
        catalog = ServiceCatalog.model_validate_json(CATALOG.read_bytes())
        route = validate_route(json.dumps(dict(status="matched", reason="match", service_ids=["vpn"],
                                               intent="plan", query="VPN 绑定")), catalog, None)
        rule = catalog.by_id(route.service_ids[0]).prerequisite_for(
            "误删 VPN 令牌配置后，给我恢复计划。", route.query, route.procedure_id)
        self.assertEqual(rule.location, "四、误删令牌配置")
