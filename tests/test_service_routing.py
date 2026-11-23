import json
from pathlib import Path
import unittest

from agent_harness.service_routing import ServiceCatalog, validate_route
from pydantic import ValidationError


SERVICE_CATALOG = Path(__file__).resolve().parents[1] / "examples" / "gdut-service-catalog.json"


class ServiceRoutingTests(unittest.TestCase):
    def setUp(self):
        self.catalog = ServiceCatalog.model_validate_json(SERVICE_CATALOG.read_bytes())
        self.good = {"status": "matched", "reason": "match", "service_ids": ["vpn"], "query": "手机 VPN"}

    def test_validate_catalog_and_no_fabricated_service(self):
        self.catalog.check_sources({"S1", "S2", "S3", "P1"})
        with self.assertRaisesRegex(ValueError, "unknown knowledge sources"):
            self.catalog.check_sources({"S1"})
        with self.assertRaisesRegex(ValueError, "unknown service"):
            validate_route(json.dumps(self.good | {"service_ids": ["payroll"]}), self.catalog, None)
        entry = self.catalog.services[0]
        with self.assertRaises(ValidationError):
            ServiceCatalog(services=(entry, entry))

    def test_single_match_and_no_invented_pending_request(self):
        self.assertEqual(validate_route(json.dumps(self.good), self.catalog, None).service_ids, ("vpn",))
        for update in ({"service_ids": ["vpn", "hosting"]}, {"continues_pending": True}, {"query": None},
                       {"question": "Which?", "service_ids": ["vpn"]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                validate_route(json.dumps(self.good | update), self.catalog, None)

    def test_status_intent_requires_enabled_hosting_capability(self):
        status = self.good | {"intent": "hosting_status", "service_ids": ["hosting"]}
        with self.assertRaisesRegex(ValueError, "enabled hosting capability"):
            validate_route(json.dumps(status), self.catalog, None)
        with self.assertRaisesRegex(ValueError, "enabled hosting capability"):
            validate_route(json.dumps(status | {"service_ids": ["vpn"]}), self.catalog, None,
                           hosting_status_available=True)
        self.assertEqual(validate_route(json.dumps(status), self.catalog, None,
                                        hosting_status_available=True).intent, "hosting_status")
