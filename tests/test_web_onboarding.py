"""Verify the launcher, credential setup, and first turn with an offline provider."""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from agent_harness.web.__main__ import main
from test_stream_assembly import chunk
from test_stream_runtime import FakeStreamingModel


class OnboardingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        self.data = root / "data"
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def launch(self):
        with patch("uvicorn.run") as run, patch("builtins.print") as print_launch, \
                patch("agent_harness.tool_registry.discover_tools"):
            self.assertEqual(main(["--workspace", str(self.workspace), "--data-dir", str(self.data)]), 0)
        app = run.call_args.args[0]
        launch = next(call.args[0] for call in print_launch.call_args_list if "#token=" in call.args[0])
        token = launch.split("#token=", 1)[1]
        return app, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
                                      headers={"Authorization": f"Bearer {token}"})

    async def test_clean_launch_saves_locally_and_first_turn_uses_key(self):
        with patch("agent_harness.providers.async_deepseek.AsyncDeepSeekModel") as provider:
            provider.return_value.__aenter__.return_value = FakeStreamingModel([
                chunk({"content": "Hello from the offline provider."}), chunk(finish="stop"),
            ])
            app, client = self.launch()
            async with app.router.lifespan_context(app), client:
                state = (await client.get("/api/state")).json()
                self.assertEqual(state["model_setup"], {"configured": False, "managed": True, "model": "deepseek-flash"})
                key = (await client.post("/api/sessions", json={})).json()["id"]
                denied = await client.post(f"/api/sessions/{key}/runs", json={"prompt": "Hello"})
                self.assertEqual(denied.status_code, 409)
                self.assertIsNone((await client.get(f"/api/sessions/{key}")).json()["run"])
                field = {"api_key": "setup-test-key"}
                self.assertEqual((await client.post("/api/model/setup", json=field,
                                                   headers={"Authorization": "invalid"})).status_code, 401)
                self.assertEqual((await client.post("/api/model/setup", json=field,
                                                   headers={"Origin": "http://foreign.test"})).status_code, 403)
                for invalid in ("", "key with spaces"):
                    invalid_response = await client.post("/api/model/setup", json={"api_key": invalid})
                    self.assertEqual(invalid_response.status_code, 400)
                    self.assertNotIn("key with spaces", invalid_response.text)

                with patch("agent_harness.web.model_setup.ModelSetup.save",
                           side_effect=OSError("private credential path")):
                    failed = await client.post("/api/model/setup", json=field)
                    self.assertEqual(failed.status_code, 503)
                    self.assertNotIn("private credential path", failed.text)
                self.assertFalse((await client.get("/api/state")).json()["model_setup"]["configured"])
                saved = await client.post("/api/model/setup", json=field)
                self.assertEqual(saved.status_code, 200)
                self.assertTrue(saved.json()["configured"])
                self.assertNotIn(field["api_key"], saved.text + (await client.get("/api/state")).text)
                self.assertNotIn("DEEPSEEK_API_KEY", os.environ)
                self.assertFalse((self.workspace / ".env").exists())
                store = self.data / "credentials" / "deepseek"
                self.assertEqual(store.stat().st_mode & 0o777, 0o600)
                provider.assert_not_called()

                await self.first_turn(client, key)
                self.assertEqual(provider.call_args.kwargs["api_key"], field["api_key"])

            provider.reset_mock()
            app, client = self.launch()
            async with app.router.lifespan_context(app), client:
                self.assertTrue((await client.get("/api/state")).json()["model_setup"]["configured"])
                self.assertEqual((await client.get(f"/api/sessions/{key}")).status_code, 200)
                provider.assert_not_called()

    async def first_turn(self, client, key):
        started = await client.post(f"/api/sessions/{key}/runs", json={"prompt": "Hello"})
        self.assertEqual(started.status_code, 202, started.text)
        async with asyncio.timeout(3):
            while True:
                snapshot = (await client.get(f"/api/sessions/{key}")).json()["run"]
                if snapshot["status"] != "running":
                    self.assertEqual(snapshot["status"], "completed")
                    return
                await asyncio.sleep(0.01)

    async def test_workspace_and_environment_bypass_setup_without_provider(self):
        (self.workspace / ".env").write_text("DEEPSEEK_API_KEY=workspace-test-key\n")
        with patch("agent_harness.providers.async_deepseek.AsyncDeepSeekModel") as provider:
            for supplied in ({}, {"DEEPSEEK_API_KEY": "env-test-key", "DEEPSEEK_MODEL": "local-override"}):
                with self.subTest(supplied=bool(supplied)), patch.dict(os.environ, supplied, clear=True):
                    app, client = self.launch()
                    async with app.router.lifespan_context(app), client:
                        state = (await client.get("/api/state")).json()
                        self.assertEqual(state["model_setup"], {"configured": True, "managed": False,
                                                               "model": supplied.get("DEEPSEEK_MODEL", "deepseek-flash")})
                        refused = await client.post("/api/model/setup", json={"api_key": "replacement"})
                        self.assertEqual(refused.status_code, 409)
                        self.assertNotIn("test-key", str(state))
                        provider.assert_not_called()
