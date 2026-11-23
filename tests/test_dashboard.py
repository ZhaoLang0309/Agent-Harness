"""The presentation dashboard serves only explicit versioned content."""

import unittest

import httpx

from agent_harness.web.dashboard import create_dashboard, load_snapshot, stamp_snapshot


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.data = load_snapshot()
        app = create_dashboard(token="test-token")
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://127.0.0.1")
        self.addAsyncCleanup(self.client.aclose)

    async def test_snapshot_is_authenticated_and_explicitly_versioned(self):
        self.assertEqual((await self.client.get("/api/dashboard")).status_code, 401)
        response = await self.client.get("/api/dashboard", headers={"Authorization": "Bearer test-token"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["revision"]), 40)
        self.assertNotIn("DEEPSEEK_API_KEY", response.text)

    async def test_no_execution_or_file_browser_endpoints(self):
        headers = {"Authorization": "Bearer test-token"}
        for route in ["/api/runs", "/api/sessions", "/api/files?path=.env"]:
            self.assertEqual((await self.client.post(route, headers=headers, json={})).status_code, 404)
        self.assertEqual((await self.client.post("/api/dashboard", headers=headers)).status_code, 405)
        self.assertEqual((await self.client.get("/static/models.json")).status_code, 404)

    async def test_foreign_hosts_and_origins_are_rejected(self):
        self.assertEqual((await self.client.get("/api/dashboard", headers={"Host": "foreign.example"})).status_code, 403)
        self.assertEqual((await self.client.get("/api/dashboard", headers={"Origin": "https://foreign.example"})).status_code, 403)

    async def test_static_page_is_offline_and_has_security_headers(self):
        response = await self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("default-src 'self'", response.headers["content-security-policy"])
        self.assertNotIn("https://", response.text)

    async def test_module_and_demo_references_are_valid(self):
        modules = {m["id"]: m for m in self.data["modules"]}
        self.assertEqual(modules["rag"]["status"], "implemented")
        self.assertEqual(modules["dashboard"]["status"], "implemented")
        self.assertEqual(modules["runtime"]["status"], "implemented")
        for key in {"memory", "workflow", "routing", "business", "concurrency"}:
            self.assertEqual(modules[key]["status"], "implemented", key)
        self.assertEqual(modules["delegation"]["status"], "planned")
        self.assertEqual(self.data["evidence"]["baseline_test_revision"], self.data["revision"])
        self.assertNotEqual(self.data["evidence"]["code_revision"], self.data["revision"])
        for flow in self.data["flows"]:
            for step in flow["steps"]:
                self.assertIn(step["module"], modules)
        self.assertTrue(all(m["status"] in {"implemented", "development", "planned"} for m in modules.values()))

    async def test_export_does_not_promote_uncommitted_code_or_measurements(self):
        original_revision = self.data["revision"]
        files = {p for m in self.data["modules"] if m["status"] == "implemented" and m["id"] not in {"rag", "dashboard"} for p in m["sources"]}
        stamped = stamp_snapshot(self.data, "a" * 40, files, "2026-11-02")
        modules = {m["id"]: m for m in stamped["modules"]}
        self.assertEqual(modules["rag"]["status"], "development")
        self.assertEqual(modules["runtime"]["status"], "implemented")
        self.assertEqual(stamped["evidence"]["scope"], self.data["evidence"]["scope"])
        self.assertEqual(self.data["revision"], original_revision)
        files.update(modules["rag"]["sources"])
        delivered = stamp_snapshot(self.data, "b" * 40, files, "2026-11-02")
        self.assertEqual(next(m for m in delivered["modules"] if m["id"] == "rag")["status"], "implemented")
        self.assertEqual(next(m for m in delivered["modules"] if m["id"] == "delegation")["status"], "planned")
