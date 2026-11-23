import json
import unittest

from agent_harness.business_lookup import HostingRecord
from agent_harness.hosting_acceptance import AcceptanceDecision, AcceptanceSnapshot, assess_hosting_acceptance


class AcceptanceTests(unittest.TestCase):
    def test_only_a_matching_current_pass_can_complete(self):
        number = "HT-1001"
        record = HostingRecord(application_number=number, status="approved", updated_at="2026-11-20T10:00:00+08:00")
        decision = AcceptanceDecision(id="AC-1", application_number=number, implementation_revision=1,
                                      outcome="passed", basis="指定机位安装已核验", recorded_at=record.updated_at)
        current = AcceptanceSnapshot(application=record, implementation_revision=1, decision=decision)
        self.assertEqual(assess_hosting_acceptance(number, current).status, "passed")
        self.assertEqual(assess_hosting_acceptance("HT-1002", current).status, "unavailable")
        wrong = current.model_copy(update={"decision": decision.model_copy(update={"application_number": "HT-1002"})})
        self.assertEqual(assess_hosting_acceptance(number, wrong).status, "unavailable")
        stale = assess_hosting_acceptance(number, current.model_copy(update={"implementation_revision": 2}))
        self.assertEqual(stale.status, "stale")
        self.assertIsNone(stale.snapshot.decision)
        self.assertEqual(assess_hosting_acceptance(number, AcceptanceSnapshot(application=record)).status, "pending")
        self.assertEqual(assess_hosting_acceptance(number, None).status, "not_found")


class ParentAcceptanceTests(unittest.TestCase):
    def test_composite_parent_pass_binds_both_current_decisions(self):
        from agent_harness.hosting_acceptance import CompositeAcceptanceSnapshot

        number = "HT-1001"
        timestamp = "2026-11-20T10:00:00+08:00"
        rows = [
            {"child_id": child, "work_revision": revision, "decision": {
                "id": decision_id, "application_number": number, "child_id": child,
                "work_revision": revision, "outcome": "passed", "basis": "核验通过", "recorded_at": timestamp,
            }}
            for child, revision, decision_id in (
                ("rack_installation", 1, "R1"), ("network_connectivity", 2, "N2"),
            )
        ]
        parent = {"id": "P1", "application_number": number, "source": "模拟网络中心",
                  "basis": "整单通过", "recorded_at": timestamp,
                  "bindings": [{"child_id": row["child_id"], "work_revision": row["work_revision"],
                                "decision_id": row["decision"]["id"]} for row in rows]}
        application = HostingRecord(application_number=number, status="approved", updated_at=timestamp)

        def assess(children, decision=parent):
            composite = CompositeAcceptanceSnapshot.model_validate_json(json.dumps(
                {"children": children, "parent_decision": decision}))
            return assess_hosting_acceptance(number, AcceptanceSnapshot(application=application, composite=composite))

        self.assertEqual(assess(rows).status, "passed")
        replaced = rows[1] | {"decision": rows[1]["decision"] | {"id": "N2-REPLACED"}}
        self.assertEqual(assess([rows[0], replaced]).status, "awaiting_parent")
        stale = assess([rows[0], rows[1] | {"work_revision": 3}])
        self.assertEqual(stale.status, "unavailable")
        self.assertEqual([child.status for child in stale.children], ["passed", "stale"])
        self.assertIsNone(stale.children[1].decision)
        self.assertIsNone(stale.parent_decision)
        self.assertEqual(assess([rows[0]]).status, "unavailable")
