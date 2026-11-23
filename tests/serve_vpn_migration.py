"""Run the two-service offline demo with scripted VPN record changes."""

from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch

from agent_harness.business_lookup import SimulatedHostingLookup
from agent_harness.service_reads import SimulatedVPNLookup
from agent_harness.web.__main__ import main


FIXTURES = Path(__file__).with_name("fixtures")


def serve() -> int:
    counts = Counter()
    original = SimulatedVPNLookup.lookup
    hosting_lookup = SimulatedHostingLookup.lookup_hosting_application

    async def scripted(adapter, number, principal):
        counts[number] += 1
        if number == "VPN-1001" and counts[number] == 6:
            raise TimeoutError("Simulated VPN lookup timeout.")
        result = await original(adapter, number, principal)
        if number == "VPN-1001" and counts[number] >= 3 and result.record:
            return result.model_copy(update={"record": result.record.model_copy(update={
                "status": "待用户反馈", "updated_at": "2026-11-20T10:00:00+08:00",
            })})
        return result

    async def hosting_with_timeout(adapter, number, principal):
        counts[number] += 1
        if number == "HT-1001" and counts[number] == 4:
            raise TimeoutError("Simulated cross-service switch timeout.")
        return await hosting_lookup(adapter, number, principal)

    with (patch.object(SimulatedVPNLookup, "lookup", scripted),
          patch.object(SimulatedHostingLookup, "lookup_hosting_application", hosting_with_timeout)):
        return main(["--demo",
                     "--demo-hosting-records", str(FIXTURES / "gdut_hosting_status.json"),
                     "--demo-vpn-records", str(FIXTURES / "gdut_vpn_incidents.json"),
                     *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(serve())
