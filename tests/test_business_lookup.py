from pathlib import Path
import unittest

from agent_harness.business_lookup import SimulatedHostingLookup, resolve_application_number


FIXTURE = Path(__file__).resolve().with_name("fixtures") / "gdut_hosting_status.json"
TEACHING = "demo-teaching-clerk"


class BusinessLookupTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.adapter = SimulatedHostingLookup.from_file(FIXTURE)

    def test_number_resolution(self):
        for text, expected in (
            ("看看ht-1001审批了吗", "HT-1001"),
            ("HT-1001 和 ht-1001", "HT-1001"),
            ("HT-1001 和 HT-2001", None),
            ("HT-10010", None),
            ("XHT-1001", None),
            ("HT-１００１", None),
            ("HT-1001 和 HT-123", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(resolve_application_number(text, same_matter=True, active="HT-2001"), expected)
        self.assertEqual(resolve_application_number("这单呢？", same_matter=True, active="HT-1001"), "HT-1001")
        self.assertIsNone(resolve_application_number("查另一单", same_matter=False, active="HT-1001"))

    async def test_exact_match_and_projected_record(self):
        outcome = await self.adapter.lookup_hosting_application("HT-1001", TEACHING)
        self.assertEqual(outcome.status, "found")
        self.assertEqual(outcome.record.status, "approved")
        self.assertEqual(outcome.record.updated_at, "2026-11-20T10:30:00+08:00")
        self.assertNotIn("visible_to", outcome.record.model_dump())

    async def test_checks_access_per_read_and_hides_unavailable_records(self):
        allowed = await self.adapter.lookup_hosting_application("HT-2001", "demo-research-clerk")
        denied = await self.adapter.lookup_hosting_application("HT-2001", TEACHING)
        missing = await self.adapter.lookup_hosting_application("HT-9999", TEACHING)
        self.assertEqual(allowed.status, "found")
        self.assertEqual(denied, missing)
        self.assertIsNone(denied.record)

    async def test_rejects_noncanonical_input(self):
        with self.assertRaises(ValueError):
            await self.adapter.lookup_hosting_application("HT-10010", TEACHING)
