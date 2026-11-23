"""Offline concurrency checks with no model provider."""

import asyncio
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

import httpx

from agent_harness.business_lookup import SimulatedHostingLookup
from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.schema import Corpus
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.service_reads import ServiceReader, SimulatedVPNLookup
from agent_harness.service_routing import ServiceCatalog
from agent_harness.tool_registry import ToolRegistry
from agent_harness.web.admission import RunAdmission
from agent_harness.web.concurrent_demo import create_concurrent_app
from agent_harness.web.controller import UIController, UIError
from agent_harness.web.demo import DemoModel
from test_rag_retrieval import corpus


class AdmissionTests(unittest.TestCase):
    def test_slots_are_bounded_closed_and_released_once(self):
        admission = RunAdmission(2)
        first = admission.try_acquire()
        second = admission.try_acquire()
        self.assertIsNone(admission.try_acquire())
        first.release()
        first.release()
        self.assertEqual(admission.in_use, 1)
        third = admission.try_acquire()
        admission.close()
        self.assertIsNone(admission.try_acquire())
        second.release()
        third.release()
        self.assertEqual(admission.in_use, 0)


FIXTURES = Path(__file__).resolve().with_name("fixtures")
SERVICE_CATALOG = Path(__file__).resolve().parents[1] / "examples" / "gdut-service-catalog.json"
ACTORS = ("demo-teaching-clerk", "demo-research-clerk", "demo-capacity-probe")


@asynccontextmanager
async def scripted_models():
    yield DemoModel()


class ConcurrentRunsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        template = corpus().evidence[0]
        evidence = tuple(template.model_copy(update={"source_id": source, "id": f"E{i:016x}"})
                         for i, source in enumerate(("P1", "S1", "S2", "S3")))
        knowledge = VersionedKnowledge("concurrent", LocalKnowledge(Corpus("concurrent", evidence)))
        catalog = ServiceCatalog.model_validate_json(SERVICE_CATALOG.read_bytes())
        self.hosting = SimulatedHostingLookup.from_file(FIXTURES / "gdut_hosting_status.json")
        self.vpn = SimulatedVPNLookup.from_file(FIXTURES / "gdut_vpn_incidents.json")
        self.admission = RunAdmission(2)

        async def read_vpn(number, principal):
            return await self.vpn.lookup(number, principal)

        self.controllers = {
            token: UIController(workspace=root, data_dir=root / "state", model_factory=scripted_models,
                                registry=ToolRegistry(), knowledge=knowledge, service_catalog=catalog,
                                principal=principal, hosting_lookup=self.hosting,
                                service_readers={"vpn": ServiceReader(read_vpn)},
                                admission=self.admission, read_only=True)
            for token, principal in zip("ABC", ACTORS)
        }
        for controller in self.controllers.values():
            self.addAsyncCleanup(controller.close)
        app = create_concurrent_app(self.controllers, self.admission)
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"))
        self.keys = {token: item.create_session()["id"] for token, item in self.controllers.items()}

    async def request(self, token, method, path, status, **payload):
        response = await self.client.request(method, "/api" + path, headers={"Authorization": f"Bearer {token}"},
                                             json=payload if method == "POST" else None)
        self.assertEqual(response.status_code, status, response.text)
        return response

    async def start(self, token, prompt, status=202):
        key = self.keys[token]
        return await self.request(token, "POST", f"/sessions/{key}/runs", status, prompt=prompt)

    def run_for(self, token):
        return self.controllers[token]._runs[self.keys[token]]

    async def wait(self, operation):
        return await asyncio.wait_for(operation, 3)

    async def test_cc01_parallel_reads_keep_sessions_and_events_scoped(self):
        entered, release = asyncio.Event(), asyncio.Event()
        lookup = self.hosting.lookup_hosting_application

        async def holding(number, principal):
            entered.set()
            await release.wait()
            return await lookup(number, principal)

        with patch.object(self.hosting, "lookup_hosting_application", side_effect=holding):
            try:
                started = (await self.start("A", "HT-1001 进度如何？")).json()
                await self.wait(entered.wait())
                await self.start("B", "VPN-2001 进度如何？")
                await self.wait(self.run_for("B").task)
                self.assertFalse(self.run_for("A").task.done())
                await self.request("B", "GET", f"/sessions/{self.keys['A']}", 404)
                await self.request("B", "POST", f"/runs/{started['id']}/cancel", 404)
                await self.request("A", "POST", f"/runs/{self.run_for('B').id}/cancel", 404)
                await self.request("invalid", "GET", "/state", 401)
                await self.request("B", "POST", "/knowledge/publish", 404)
                state = (await self.request("B", "GET", f"/sessions/{self.keys['B']}", 200)).json()
                self.assertEqual(state["run"]["id"], self.run_for("B").id)
                self.assertTrue(state["run"]["events"])
                self.assertEqual(state["knowledge_turns"][-1]["business_lookup"]["record"]["application_number"], "VPN-2001")
                self.assertNotIn(started["id"], str(state))
                self.assertNotIn("HT-1001", str(state))
            finally:
                release.set()
                await self.wait(self.run_for("A").task)
        self.assertEqual(self.run_for("A").status, "completed")

    async def test_cc02_and_cc03_cleanup_retains_slot_and_rejected_starts_do_no_work(self):
        entered, other_entered = asyncio.Event(), asyncio.Event()
        cleanup_started, finish_cleanup, release_other = asyncio.Event(), asyncio.Event(), asyncio.Event()
        hosting, vpn = self.hosting.lookup_hosting_application, self.vpn.lookup

        async def slow_hosting(number, principal):
            if principal != ACTORS[0]:
                return await hosting(number, principal)
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cleanup_started.set()
                await finish_cleanup.wait()

        async def slow_vpn(number, principal):
            other_entered.set()
            await release_other.wait()
            return await vpn(number, principal)

        with (patch.object(self.hosting, "lookup_hosting_application", side_effect=slow_hosting) as calls,
              patch.object(self.vpn, "lookup", side_effect=slow_vpn)):
            try:
                await self.start("A", "HT-1001 进度如何？")
                await self.start("B", "VPN-2001 进度如何？")
                await self.wait(entered.wait())
                await self.wait(other_entered.wait())
                self.assertEqual(self.admission.in_use, 2)
                self.assertIn("capacity", (await self.start("C", "HT-1001 进度如何？", 429)).json()["error"])
                await self.start("A", "HT-1001 进度如何？", 409)
                self.assertEqual(calls.await_count, 1)
                self.assertNotIn(self.keys["C"], self.controllers["C"]._runs)
                stopped = monotonic()
                await self.request("A", "POST", f"/runs/{self.run_for('A').id}/cancel", 200)
                await self.wait(cleanup_started.wait())
                self.assertEqual(self.run_for("A").status, "stopping")
                await self.start("C", "HT-1001 进度如何？", 429)
                self.assertEqual(self.admission.in_use, 2)
                finish_cleanup.set()
                await self.wait(self.run_for("A").task)
                elapsed = monotonic() - stopped
                print(f"CC-02 stop to settled cleanup: {elapsed * 1000:.1f} ms")
                self.assertEqual(self.run_for("A").status, "cancelled")
                self.assertFalse(self.run_for("B").task.done())
                await self.start("C", "HT-1001 进度如何？")
                await self.wait(self.run_for("C").task)
                self.assertEqual(calls.await_count, 2)
            finally:
                finish_cleanup.set()
                release_other.set()
        await self.wait(self.run_for("B").task)
        self.assertEqual(self.admission.in_use, 0)
        await self.start("A", "HT-1001 进度如何？")
        await self.wait(self.run_for("A").task)
        self.assertEqual(self.run_for("A").status, "completed")

    async def test_cc03_failures_before_scheduling_release_slot(self):
        controller = self.controllers["A"]
        key = self.keys["A"]
        with patch.object(controller.preferences, "read", side_effect=OSError("private detail")):
            with self.assertRaises(UIError):
                controller.start(key, "HT-1001 进度如何？")
        self.assertEqual(self.admission.in_use, 0)
        with patch("agent_harness.web.controller.asyncio.create_task", side_effect=RuntimeError("setup")):
            with self.assertRaises(RuntimeError):
                controller.start(key, "HT-1001 进度如何？")
        self.assertEqual(self.admission.in_use, 0)
        self.assertIsNone(controller.active())
        self.assertNotIn(key, controller._runs)

    async def test_shutdown_closes_admission_and_joins_adapter_cleanup(self):
        entered, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        started, shutdown = asyncio.Event(), asyncio.Event()

        async def lookup(number, principal):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cleaning.set()
                await release.wait()

        async def receive():
            if not started.is_set():
                return {"type": "lifespan.startup"}
            await shutdown.wait()
            return {"type": "lifespan.shutdown"}

        async def send(event):
            if event["type"] == "lifespan.startup.complete":
                started.set()

        app = create_concurrent_app(self.controllers, self.admission)
        with patch.object(self.hosting, "lookup_hosting_application", side_effect=lookup):
            lifespan = asyncio.create_task(app({"type": "lifespan"}, receive, send))
            try:
                await self.wait(started.wait())
                await self.start("A", "HT-1001 进度如何？")
                await self.wait(entered.wait())
                shutdown.set()
                await self.wait(cleaning.wait())
                self.assertEqual(self.admission.in_use, 1)
                await self.start("C", "HT-1001 进度如何？", 409)
                self.assertFalse(lifespan.done())
            finally:
                shutdown.set()
                release.set()
                await self.wait(lifespan)
        self.assertEqual(self.run_for("A").status, "cancelled")
        self.assertTrue(self.admission.closed)
        self.assertEqual(self.admission.in_use, 0)

    async def test_cc04_elapsed_baseline_uses_same_workload(self):
        hosting, vpn = self.hosting.lookup_hosting_application, self.vpn.lookup

        async def slow(number, principal):
            await asyncio.sleep(0.15)
            return await hosting(number, principal)

        async def fast(number, principal):
            await asyncio.sleep(0.025)
            return await vpn(number, principal)

        with (patch.object(self.hosting, "lookup_hosting_application", side_effect=slow),
              patch.object(self.vpn, "lookup", side_effect=fast)):
            began = monotonic()
            await self.start("A", "HT-1001 进度如何？")
            await self.wait(self.run_for("A").task)
            await self.start("B", "VPN-2001 进度如何？")
            await self.wait(self.run_for("B").task)
            serial = monotonic() - began
            began = monotonic()
            await self.start("A", "HT-1001 进度如何？")
            await self.start("B", "VPN-2001 进度如何？")
            await self.wait(self.run_for("B").task)
            fast_elapsed = monotonic() - began
            self.assertFalse(self.run_for("A").task.done())
            await self.wait(self.run_for("A").task)
            concurrent = monotonic() - began
        print(f"CC-04 serial: {serial * 1000:.1f} ms; concurrent total: {concurrent * 1000:.1f} ms; "
              f"concurrent fast completion: {fast_elapsed * 1000:.1f} ms")
