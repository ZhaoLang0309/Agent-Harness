from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.business_lookup import resolve_business_number
from agent_harness.cases import CaseStore
from agent_harness.service_reads import SimulatedVPNLookup


class ServiceReadsTests(unittest.IsolatedAsyncioTestCase):
    def test_number_resolution_does_not_fall_back_across_services(self):
        def resolve(prompt):
            return resolve_business_number(prompt, prefix="VPN", known_prefixes=("VPN", "HT"),
                                           same_matter=True, active="VPN-1001")
        self.assertEqual(resolve("这单呢？"), "VPN-1001")
        self.assertEqual(resolve("vpn-1002 呢？"), "VPN-1002")
        self.assertIsNone(resolve("这单 HT-1001 呢？"))
        self.assertIsNone(resolve("VPN-1001 还是 HT-1001"))
        self.assertIsNone(resolve("这单 VPN-10010 呢？"))

    def test_personal_case_key_includes_service(self):
        with TemporaryDirectory() as directory:
            store = CaseStore(Path(directory), scope="test")
            store.save("VPN-1001", service_id="vpn", follow_up="确认诊断反馈")
            self.assertIsNone(store.get("VPN-1001"))
            self.assertEqual(store.get("VPN-1001", service_id="vpn").follow_up, "确认诊断反馈")

    async def test_record_visibility_does_not_disclose_existence(self):
        lookup = SimulatedVPNLookup.from_file(
            Path(__file__).resolve().with_name("fixtures") / "gdut_vpn_incidents.json")
        allowed = await lookup.lookup("VPN-1001", "demo-teaching-clerk")
        forbidden = await lookup.lookup("VPN-2001", "demo-teaching-clerk")
        missing = await lookup.lookup("VPN-9999", "demo-teaching-clerk")
        self.assertEqual(allowed.record.status, "处理中")
        self.assertEqual(forbidden, missing)
