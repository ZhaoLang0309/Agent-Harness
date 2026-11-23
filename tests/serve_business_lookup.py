"""Run the offline Web demo with the fixed BQ acceptance observations."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_harness.business_lookup import SimulatedHostingLookup, SimulatedHostingRecord
from agent_harness.web.__main__ import main


FIXTURE = Path(__file__).with_name("fixtures") / "gdut_hosting_status.json"


def main_with_fixtures() -> int:
    read = SimulatedHostingLookup.lookup_hosting_application
    teaching_record = json.loads(FIXTURE.read_bytes())[0]
    earlier = SimulatedHostingRecord.model_validate_json(json.dumps(teaching_record | {
        "status": "under_review", "updated_at": "2026-11-20T09:00:00+08:00", "next_step": None,
    }))
    revoked = SimulatedHostingRecord.model_validate_json(json.dumps(teaching_record | {"visible_to": []}))
    # One ordered run of browser_business_lookup.cjs starts on an empty state.
    teaching_reads = 0

    async def scripted_read(self, number, principal):
        nonlocal teaching_reads
        if number == "HT-1001":
            teaching_reads += 1
            if teaching_reads == 4:
                raise TimeoutError("BQ-04 simulated lookup timeout")
            if teaching_reads == 5:
                return await read(SimulatedHostingLookup((earlier,)), number, principal)
            if teaching_reads == 8:
                return await read(SimulatedHostingLookup((revoked,)), number, principal)
        return await read(self, number, principal)

    with patch.object(SimulatedHostingLookup, "lookup_hosting_application", scripted_read):
        return main(["--demo", "--demo-hosting-records", str(FIXTURE), *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main_with_fixtures())
