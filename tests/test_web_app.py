"""Local HTTP boundary checks without sockets or model APIs."""

import unittest

import httpx

from agent_harness.web.app import create_app
from test_web_controller import UIControllerFixture


class WebAppTests(UIControllerFixture, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.app = create_app(self.controller, token="test-token", mode="test")
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                       base_url="http://127.0.0.1:8765")
        self.addAsyncCleanup(self.client.aclose)
        self.headers = {"Authorization": "Bearer test-token"}

    async def test_assets_and_api_require_separate_access(self):
        page = await self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("default-src 'self'", page.headers["content-security-policy"])
        self.assertNotIn("test-token", page.text)
        self.assertEqual((await self.client.get("/api/state")).status_code, 401)
        response = await self.client.get("/api/state", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "test")

    async def test_foreign_origin_and_host_rejected_even_with_token(self):
        foreign = await self.client.post("/api/sessions", headers={**self.headers, "Origin": "https://evil.example"})
        self.assertEqual(foreign.status_code, 403)
        rebound = await self.client.get("/api/state", headers={**self.headers, "Host": "evil.example"})
        self.assertEqual(rebound.status_code, 403)

    async def test_invalid_prompt_boolean_and_unknown_fields_rejected(self):
        session = (await self.client.post("/api/sessions", headers=self.headers)).json()
        for prompt in ["", "   ", True, "x" * 12001]:
            r = await self.client.post(f"/api/sessions/{session['id']}/runs",
                                       headers=self.headers, json={"prompt": prompt})
            self.assertEqual(r.status_code, 400)
        r = await self.client.post(f"/api/sessions/{session['id']}/runs",
                                   headers=self.headers, json={"prompt": "Go", "workspace": "/"})
        self.assertEqual(r.status_code, 400)
        r = await self.client.post("/api/runs/missing/approve", headers=self.headers,
                                   json={"approval_id": "x", "allowed": "yes"})
        self.assertEqual(r.status_code, 400)

    async def test_http_flow_duplicate_start_and_strict_confirmation(self):
        session = (await self.client.post("/api/sessions", headers=self.headers)).json()
        path = f"/api/sessions/{session['id']}"
        r = await self.client.post(path + "/runs", headers=self.headers, json={"prompt": "Observe"})
        self.assertEqual(r.status_code, 202)
        run_id = r.json()["id"]
        self.assertEqual((await self.client.post(path + "/runs", headers=self.headers,
                                                json={"prompt": "Again"})).status_code, 409)
        run = self.controller._active
        await self.wait_for(lambda: run.pending is not None)
        approval = {"approval_id": run.pending["id"], "allowed": True}
        r = await self.client.post(f"/api/runs/{run_id}/approve", headers=self.headers, json=approval)
        self.assertEqual(r.status_code, 200)
        await run.task
        state = (await self.client.get(path, headers=self.headers)).json()
        self.assertEqual(state["run"]["status"], "completed")
        self.assertEqual(state["messages"][-1]["content"], "Done")
        self.assertEqual((await self.client.post(f"/api/runs/{run_id}/approve", headers=self.headers,
                                                json=approval)).status_code, 409)

    async def test_body_limit_and_unknown_session(self):
        r = await self.client.post("/api/runs/no/approve", headers=self.headers, content="x" * 65537)
        self.assertEqual(r.status_code, 413)
        self.assertEqual((await self.client.get("/api/sessions/../no", headers=self.headers)).status_code, 404)

    async def test_message_renderer_and_markdown_dependency_are_local_assets(self):
        for name in ["app.js", "message-renderer.js", "marked.umd.js", "style.css"]:
            result = await self.client.get(f"/static/{name}")
            self.assertEqual(result.status_code, 200)
            self.assertIn("no-store", result.headers["cache-control"])
        page = (await self.client.get("/")).text
        self.assertIn('/static/message-renderer.js', page)
        self.assertNotIn('src="https://', page)
        self.assertEqual((await self.client.get("/static/unknown.js")).status_code, 404)


if __name__ == "__main__":
    unittest.main()
