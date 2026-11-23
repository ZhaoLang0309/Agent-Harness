"""Launch three independent loopback identities against one handoff fixture."""

import argparse
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from agent_harness.hosting_acceptance import AcceptanceDecision
from agent_harness.hosting_handoff import HostingHandoffs
from agent_harness.hosting_submission import SimulatedHostingSubmission
from agent_harness.web.__main__ import main


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_handoffs.json"
EMPLOYEES = ("E-101", "E-102", "E-103")
URL = re.compile(r"Open (http://127\.0\.0\.1:\d+/#token=[\w-]+)")


def revoke_employee(service: HostingHandoffs, number: str, employee: str) -> None:
    with closing(service._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        shared = service._case(db, number)
        assert shared is not None
        updated = shared.model_copy(update={
            "readers": tuple(value for value in shared.readers if value != employee),
            "receivers": tuple(value for value in shared.receivers if value != employee),
        })
        db.execute("UPDATE cases SET payload=? WHERE number=?", (updated.model_dump_json(), number))


def advance_workflow_acceptance(service: HostingHandoffs, number: str, principal: str) -> None:
    """Supply simulated business updates for the newly submitted workflow case."""
    with closing(service._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM applications WHERE number=?", (number,)).fetchone():
            return
        shared = service._case(db, number)
        if shared is None or shared.responsible != principal or principal not in shared.readers:
            return
        decision = shared.acceptance_decision
        recorded_at = (datetime.fromisoformat(shared.updated_at) + timedelta(minutes=1)).isoformat()
        if shared.implementation_revision is None:
            updated = shared.model_copy(update={"status": "approved", "implementation_revision": 1,
                                               "updated_at": recorded_at})
        elif decision is None:
            returned = AcceptanceDecision(id="AC-WORKFLOW-R1", application_number=number, implementation_revision=1,
                                          outcome="returned", basis="指定机位安装记录缺失",
                                          correction="请补齐安装确认", recorded_at=recorded_at)
            updated = shared.model_copy(update={"acceptance_decision": returned, "updated_at": recorded_at})
        elif decision.outcome == "returned":
            passed = AcceptanceDecision(id="AC-WORKFLOW-R2", application_number=number, implementation_revision=2,
                                        outcome="passed", basis="补正后指定机位安装已核验",
                                        recorded_at=recorded_at)
            updated = shared.model_copy(update={"implementation_revision": 2, "acceptance_decision": passed,
                                               "updated_at": passed.recorded_at})
        else:
            return
        db.execute("UPDATE cases SET payload=? WHERE number=?", (updated.model_dump_json(), number))


def serve_employee(args: list[str]) -> int:
    confirm = HostingHandoffs.confirm_handoff
    submit = SimulatedHostingSubmission.submit_hosting_draft
    lookup_acceptance = HostingHandoffs.lookup_hosting_acceptance
    lose_response = "--lose-submit-response" in args
    verify_result = "--verify-result" in args

    def confirm_with_revocation(self, preview_id, principal, *, session_id):
        item = confirm(self, preview_id, principal, session_id=session_id)
        if item.application_number == "HT-1005" and item.status == "pending":
            revoke_employee(self, item.application_number, item.recipient)
        return item

    async def submit_with_response_loss(self, request, principal):
        receipt = await submit(self, request, principal)
        if receipt.status == "accepted":
            raise TimeoutError("Simulated response loss after committing the application.")
        return receipt

    async def lookup_with_business_updates(self, number, principal):
        advance_workflow_acceptance(self, number, principal)
        return await lookup_acceptance(self, number, principal)

    with ExitStack() as patches:
        patches.enter_context(patch.object(HostingHandoffs, "confirm_handoff", confirm_with_revocation))
        if lose_response:
            patches.enter_context(patch.object(SimulatedHostingSubmission, "submit_hosting_draft",
                                               submit_with_response_loss))
        if verify_result:
            patches.enter_context(patch.object(HostingHandoffs, "lookup_hosting_acceptance",
                                               lookup_with_business_updates))
        return main(["--demo", "--demo-hosting-handoffs", str(FIXTURE),
                     *(arg for arg in args if arg not in {"--lose-submit-response", "--verify-result"})])


def launch_employees(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", required=True)
    args, rest = parser.parse_known_args(argv)
    if "--verify-result" in rest and "--demo-hosting-drafts" not in rest:
        parser.error("--verify-result requires the combined draft fixture.")

    def stop(_signal, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    with TemporaryDirectory() as directory:
        children = []
        try:
            for offset, employee in enumerate(EMPLOYEES):
                log = Path(directory) / employee
                with log.open("w") as output:
                    process = subprocess.Popen([
                        sys.executable, __file__, "--fixture-child", "--demo-employee", employee,
                        "--port", str(args.port + offset), "--data-dir", args.data_dir, *rest,
                    ], stdout=output, stderr=subprocess.STDOUT)
                children.append((process, employee, log))
            deadline = monotonic() + 30
            for process, employee, log in children:
                while monotonic() < deadline:
                    status = log.read_text()
                    match = URL.search(status)
                    if match and "Uvicorn running on" in status:
                        print(employee, match[1], flush=True)
                        break
                    if process.poll() is not None:
                        raise SystemExit(f"Fixture server failed for {employee}.")
                    sleep(0.1)
                else:
                    raise SystemExit(f"Fixture server did not become ready for {employee}.")
            while all(process.poll() is None for process, _, _ in children):
                sleep(0.2)
            return 1
        finally:
            for process, _, _ in children:
                if process.poll() is None:
                    process.terminate()
            for process, _, _ in children:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture-child"]:
        raise SystemExit(serve_employee(sys.argv[2:]))
    raise SystemExit(launch_employees(sys.argv[1:]))
