"""Simulate child correction and separate parent review between authorized reads."""

from contextlib import closing
from pathlib import Path
import sys
from unittest.mock import patch

from agent_harness.hosting_acceptance import ChildDecision, ChildPassBinding, ParentDecision
from agent_harness.hosting_handoff import HostingHandoffs
from agent_harness.web.__main__ import main


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_parent_acceptance.json"


def set_business_stage(authority: HostingHandoffs, stage: str) -> None:
    number = "HT-1001"
    with closing(authority._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = authority._case(db, number)
        snapshot = row.composite_acceptance
        rack, network = snapshot.children
        if stage == "corrected":
            current = ChildDecision(id="NET-R2", application_number=number, child_id="network_connectivity",
                                    work_revision=2, outcome="passed", basis="网络连通已核验",
                                    recorded_at="2026-11-20T11:00:00+08:00")
            network = network.model_copy(update={"work_revision": 2, "decision": current})
            snapshot = snapshot.model_copy(update={"children": (rack, network), "parent_decision": None})
        elif stage in {"stale_parent", "passed"}:
            binding = ChildPassBinding(child_id="network_connectivity",
                                       work_revision=1 if stage == "stale_parent" else 2,
                                       decision_id="NET-R1" if stage == "stale_parent" else "NET-R2")
            decision = ParentDecision(
                id="WHOLE-OLD" if stage == "stale_parent" else "WHOLE-R2", application_number=number,
                source="模拟网络中心整单验收", basis="安装及网络连通均已确认",
                recorded_at="2026-11-20T11:30:00+08:00",
                bindings=(ChildPassBinding(child_id="rack_installation", work_revision=1, decision_id="RACK-R1"),
                          binding))
            snapshot = snapshot.model_copy(update={"parent_decision": decision})
        elif stage == "stale_child":
            network = network.model_copy(update={"work_revision": 3})
            snapshot = snapshot.model_copy(update={"children": (rack, network)})
        else:
            raise ValueError("Unknown fixture stage.")
        updated = row.model_copy(update={"composite_acceptance": snapshot})
        db.execute("UPDATE cases SET payload=? WHERE number=?", (updated.model_dump_json(), number))


def serve() -> int:
    original = HostingHandoffs.lookup_hosting_acceptance
    stages = iter((None, "corrected", "stale_parent", "passed", "stale_child", "timeout"))

    async def scripted(authority, number, principal):
        if (number, principal) == ("HT-1001", "E-101"):
            stage = next(stages, None)
            if stage == "timeout":
                raise TimeoutError("Simulated whole-snapshot timeout.")
            if stage:
                set_business_stage(authority, stage)
        return await original(authority, number, principal)

    with patch.object(HostingHandoffs, "lookup_hosting_acceptance", scripted):
        return main(["--demo", "--demo-hosting-handoffs", str(FIXTURE), "--demo-employee", "E-101", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(serve())
