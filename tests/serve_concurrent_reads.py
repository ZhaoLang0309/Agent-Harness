"""Launch three offline browser identities with two shared read slots."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import secrets

import uvicorn

from agent_harness.business_lookup import SimulatedHostingLookup
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.sources import load_corpus
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.service_reads import ServiceReader, SimulatedVPNLookup
from agent_harness.service_routing import load_catalog
from agent_harness.tool_registry import ToolRegistry
from agent_harness.web.admission import RunAdmission
from agent_harness.web.concurrent_demo import create_concurrent_app
from agent_harness.web.controller import UIController
from agent_harness.web.demo import DemoModel


ACTORS = {
    "A": "demo-teaching-clerk",
    "B": "demo-research-clerk",
    "C": "demo-capacity-probe",
}
FIXTURES = Path(__file__).with_name("fixtures")


class DelayedHostingLookup(SimulatedHostingLookup):
    async def lookup_hosting_application(self, number, principal):
        if principal == ACTORS["A"]:
            try:
                await asyncio.sleep(3.5)
            except asyncio.CancelledError:
                await asyncio.sleep(1)
                raise
        return await super().lookup_hosting_application(number, principal)


@asynccontextmanager
async def scripted_models():
    yield DemoModel()


def serve() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--knowledge", type=Path, required=True)
    parser.add_argument("--service-catalog", type=Path, required=True)
    args = parser.parse_args()

    corpus = load_corpus(args.knowledge)
    knowledge = VersionedKnowledge("concurrent-demo", LocalKnowledge(corpus))
    catalog = load_catalog(args.service_catalog, {unit.source_id for unit in corpus.evidence})
    hosting = DelayedHostingLookup.from_file(FIXTURES / "gdut_hosting_status.json")
    vpn = SimulatedVPNLookup.from_file(FIXTURES / "gdut_vpn_incidents.json")
    vpn_calls = 0

    async def delayed_vpn(number, principal):
        nonlocal vpn_calls
        vpn_calls += 1
        await asyncio.sleep(0.02 if vpn_calls == 1 else 4.2)
        return await vpn.lookup(number, principal)

    gate = RunAdmission(2)
    controllers = {}
    for label, principal in ACTORS.items():
        token = secrets.token_urlsafe(32)
        controllers[token] = UIController(
            workspace=Path.cwd(), data_dir=args.data_dir, model_factory=scripted_models,
            registry=ToolRegistry(), principal=principal, knowledge=knowledge,
            service_catalog=catalog, hosting_lookup=hosting, service_readers={"vpn": ServiceReader(delayed_vpn)},
            admission=gate, read_only=True,
        )
        print(f"{label} http://127.0.0.1:{args.port}/#token={token}", flush=True)

    uvicorn.run(create_concurrent_app(controllers, gate), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    serve()
