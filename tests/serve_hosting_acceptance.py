"""Serve the offline acceptance cases with deterministic record updates."""

from collections import Counter
from contextlib import closing
from pathlib import Path
import sys
from unittest.mock import patch

from agent_harness.hosting_acceptance import AcceptanceDecision
from agent_harness.hosting_handoff import HostingHandoffs
from agent_harness.web.__main__ import main
from serve_hosting_handoffs import revoke_employee


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_acceptance.json"


def correct_application(authority):
    number = "HT-1003"
    decision = AcceptanceDecision(id="AC-003-R2", application_number=number, implementation_revision=2,
                                  outcome="passed", basis="补正后指定机位安装已核验",
                                  recorded_at="2026-11-21T11:00:00+08:00")
    with closing(authority._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = authority._case(db, number)
        data = row.model_copy(update={"implementation_revision": 2, "acceptance_decision": decision})
        db.execute("UPDATE cases SET payload=? WHERE number=?", (data.model_dump_json(), number))


def serve() -> int:
    original = HostingHandoffs.lookup_hosting_acceptance
    counts = Counter()

    async def scripted(authority, number, principal):
        counts[number] += 1
        if number == "HT-1003" and counts[number] == 2:
            correct_application(authority)
        if number == "HT-1005":
            if counts[number] == 2:
                raise TimeoutError("Simulated acceptance lookup timeout.")
            if counts[number] == 3:
                revoke_employee(authority, number, principal)
        return await original(authority, number, principal)

    with patch.object(HostingHandoffs, "lookup_hosting_acceptance", scripted):
        return main(["--demo", "--demo-hosting-handoffs", str(FIXTURE), "--demo-employee", "E-101", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(serve())
