"""Start the base demo with the ordered CR browser read scenarios."""

import json
from collections import Counter
from pathlib import Path
import sys
from unittest.mock import patch

from agent_harness.business_lookup import SimulatedHostingLookup, SimulatedHostingRecord
from agent_harness.web.__main__ import main


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_cases.json"


def main_with_fixtures() -> int:
    read = SimulatedHostingLookup.lookup_hosting_application
    initial = json.loads(FIXTURE.read_bytes())[0]
    approved = SimulatedHostingRecord.model_validate_json(json.dumps(initial | {
        "status": "approved", "updated_at": "2026-11-20T10:30:00+08:00", "next_step": "等待网络中心安排托管",
    }))
    revoked = approved.model_copy(update={"visible_to": ()})
    approved_lookup = SimulatedHostingLookup((approved,))
    revoked_lookup = SimulatedHostingLookup((revoked,))
    counts = Counter()

    async def scripted_read(self, number, principal):
        counts[number] += 1
        if (number, counts[number]) in {("HT-1001", 6), ("HT-1002", 4)}:
            raise TimeoutError("CR-04 simulated lookup timeout")
        if number == "HT-1001" and counts[number] >= 4:
            current = revoked_lookup if counts[number] >= 8 else approved_lookup
            return await read(current, number, principal)
        return await read(self, number, principal)

    with patch.object(SimulatedHostingLookup, "lookup_hosting_application", scripted_read):
        return main(["--demo", "--demo-hosting-records", str(FIXTURE), *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main_with_fixtures())
