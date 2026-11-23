"""Mechanism checks for fixed-source learning, isolation, snapshots, and invalidation."""

import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx
from pydantic import ValidationError

from agent_harness.memory.experience import (
    RecoveryRecipe, SOURCE_ID, STOPS, STEPS, dependency_versions,
    experience_instructions, load_source, verify_mechanism,
)
from agent_harness.memory.learning import ExperienceLearner
from agent_harness.memory.store import ExperienceConflict, ExperienceStore
from agent_harness.web.app import create_app
from agent_harness.web.controller import UIController, UIError
from agent_harness.web.demo import DemoModel
from agent_harness.tool_registry import discover_tools, registry
from test_async_runtime import response
from test_web_controller import UIControllerFixture


def recipe():
    return RecoveryRecipe(title="Preserve concurrent edits", source_id=SOURCE_ID, trigger="file_changed",
                          steps=STEPS, stop_conditions=STOPS)


def extracted():
    reply = response()
    reply.choices[0].message.content = recipe().model_dump_json()
    return reply


class ExperienceStoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = ExperienceStore(self.root, scope="alice-workspace")
        self.dependencies = dependency_versions()

    def active(self):
        pending = self.store.candidate(recipe(), self.dependencies)
        return self.store.transition(revision=pending["revision"], state="active",
                                     dependencies=self.dependencies, checks=verify_mechanism(recipe()))

    def test_source_integrity_and_recipe_constraints(self):
        self.assertEqual(load_source()["verification"]["expected"], "Status: ready.\nOwner: teammate.\n")
        with patch("agent_harness.memory.experience.sha256") as digest:
            digest.return_value.hexdigest.return_value = "modified"
            with self.assertRaises(ValueError):
                load_source()
        for update in ({"steps": list(reversed(STEPS))}, {"stop_conditions": STOPS[:-1]}, {"source_id": "other"}):
            with self.subTest(update=update), self.assertRaises(ValidationError):
                RecoveryRecipe.model_validate(recipe().model_dump() | update)

    def test_persistence_idempotence_and_benefit_remains_unmeasured(self):
        active = self.active()
        other = ExperienceStore(self.root, scope=self.store.scope)
        self.assertEqual(other.candidate(recipe(), self.dependencies), active)
        self.assertEqual(other.get()["benefit"], "not_evaluated")
        self.assertIn("Current user goals", experience_instructions(active))

    def test_stop_delete_and_stale_changes_cannot_reactivate(self):
        active = self.active()
        stopped = self.store.transition(revision=active["revision"], state="inactive", reason="Verified counterexample.")
        self.assertEqual(stopped["state"], "inactive")
        with self.assertRaises(ExperienceConflict):
            self.store.transition(revision=active["revision"], state="active", dependencies=self.dependencies,
                                  checks=verify_mechanism(recipe()))
        deleted = self.store.transition(revision=stopped["revision"], state="deleted")
        self.assertEqual(deleted["recipe"], {})
        self.assertEqual(self.store.candidate(recipe(), self.dependencies)["state"], "deleted")
        with self.assertRaises(ExperienceConflict):
            self.store.transition(revision=deleted["revision"], state="active", dependencies=self.dependencies,
                                  checks=verify_mechanism(recipe()))

    def test_dependency_change_and_owner_isolation(self):
        active = self.active()
        changed = self.dependencies | {"tools/edit.py": "new-version"}
        stale = self.store.invalidate_dependencies(changed)
        self.assertEqual(stale["state"], "stale")
        self.assertEqual(stale["revision"], active["revision"] + 1)
        self.assertIsNone(ExperienceStore(self.root, scope="bob-workspace").get())

    def test_transaction_failure_does_not_publish(self):
        with closing(self.store._connect()) as db, db:
            db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON experiences BEGIN SELECT RAISE(ABORT, 'fail'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.candidate(recipe(), self.dependencies)
        self.assertIsNone(self.store.get())


class ExperienceLearningTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = ExperienceStore(self.root, scope="test")
        self.model = Mock(generate=AsyncMock(return_value=extracted()))

        @asynccontextmanager
        async def models():
            yield self.model
        self.learner = ExperienceLearner(self.store, models)
        self.addAsyncCleanup(self.learner.close)

    async def learn(self):
        self.learner.start()
        await self.learner.task

    async def test_extraction_verification_and_duplicate_source(self):
        await self.learn()
        self.assertEqual(self.learner.status["status"], "completed")
        self.assertEqual(self.store.get()["state"], "active")
        self.learner.start()
        self.assertEqual(self.model.generate.await_count, 1)
        request = self.model.generate.call_args.kwargs
        self.assertIsNone(request["tools"])
        self.assertEqual(json.loads(request["messages"][1]["content"])["id"], SOURCE_ID)

    async def test_invalid_output_is_not_activated_and_can_retry(self):
        reply = response()
        reply.choices[0].message.content = "invalid"
        self.model.generate.return_value = reply
        await self.learn()
        self.assertEqual(self.learner.status, {"status": "error", "error": "invalid_recipe"})
        self.assertIsNone(self.store.get())
        self.model.generate.return_value = extracted()
        await self.learn()
        self.assertEqual(self.store.get()["state"], "active")

    async def test_cancel_before_start_and_during_model_call(self):
        self.learner.start()
        self.learner.cancel()
        await asyncio.gather(self.learner.task, return_exceptions=True)
        self.assertEqual(self.learner.status["status"], "cancelled")
        entered, finished = asyncio.Event(), asyncio.Event()
        async def generate(**kwargs):
            entered.set()
            try:
                await asyncio.sleep(30)
            finally:
                finished.set()
        self.model.generate.side_effect = generate
        self.learner.start()
        await entered.wait()
        await self.learner.close()
        self.assertTrue(finished.is_set())
        self.assertIsNone(self.store.get())

    async def test_delete_during_verification_cannot_resurrect(self):
        entered, release = asyncio.Event(), asyncio.Event()
        async def verify(*args, **kwargs):
            entered.set()
            await release.wait()
            return verify_mechanism(recipe())
        with patch("agent_harness.memory.learning.run_sync_owned", side_effect=verify):
            self.learner.start()
            await entered.wait()
            candidate = self.store.get()
            self.store.transition(revision=candidate["revision"], state="deleted")
            release.set()
            await self.learner.task
        self.assertEqual(self.store.get()["state"], "deleted")

    async def test_cancel_after_candidate_leaves_it_inactive(self):
        entered = asyncio.Event()
        async def verify(*args, **kwargs):
            entered.set()
            await asyncio.sleep(30)
        with patch("agent_harness.memory.learning.run_sync_owned", side_effect=verify):
            self.learner.start()
            await entered.wait()
            await self.learner.close()
        self.assertEqual(self.store.get()["state"], "inactive")

    async def test_revalidation_uses_no_model_and_keeps_benefit_separate(self):
        await self.learn()
        active = self.store.get()
        self.store.transition(revision=active["revision"], state="inactive")
        self.learner.start(revision=self.store.get()["revision"])
        await self.learner.task
        self.assertEqual(self.model.generate.await_count, 1)
        self.assertEqual(self.store.get()["state"], "active")
        self.assertEqual(self.store.get()["benefit"], "not_evaluated")


class ExperienceUITests(UIControllerFixture, unittest.IsolatedAsyncioTestCase):
    async def controller_with_experience(self):
        discover_tools()
        controller = UIController(workspace=self.root, data_dir=self.root / "experience-state",
                                  model_factory=self.models, registry=registry.select(["read", "edit"]))
        self.addAsyncCleanup(controller.close)
        candidate = controller.experiences.candidate(recipe(), dependency_versions())
        controller.experiences.transition(revision=candidate["revision"], state="active",
                                          dependencies=dependency_versions(), checks=verify_mechanism(recipe()))
        return controller

    async def test_cross_session_reuse_and_deletion_stop_future_injection(self):
        controller = await self.controller_with_experience()
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        session = controller.create_session()["id"]
        run = controller.start(session, "修改文件中的状态")
        await run.task
        self.assertEqual(run.experience["id"], SOURCE_ID)
        request = self.model.generate.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Applicable recovery experience", request)
        self.assertNotIn("Applicable recovery experience", run.result.messages[0]["content"])
        active = controller.experiences.get()
        controller.experiences.transition(revision=active["revision"], state="deleted")
        run2 = controller.start(controller.create_session()["id"], "修改文件中的状态")
        await run2.task
        self.assertIsNone(run2.experience)
        self.assertEqual(controller.session(session)["experience_history"][0]["experience"]["revision"], active["revision"])

    async def test_unrelated_task_and_knowledge_tools_have_no_matching_experience(self):
        from agent_harness.rag.retrieval import LocalKnowledge
        from agent_harness.rag.versioned import VersionedKnowledge
        from test_rag_retrieval import corpus
        from test_web_knowledge import answer
        controller = await self.controller_with_experience()
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        run = controller.start(controller.create_session()["id"], "Hello")
        await run.task
        self.assertIsNone(run.experience)
        controller.knowledge = VersionedKnowledge("kb", LocalKnowledge(corpus()))
        self.model.generate.return_value = answer()
        run2 = controller.start(controller.create_session()["id"], "修改格式的含义是什么")
        await run2.task
        self.assertIsNone(run2.experience)

    async def test_snapshot_and_dependency_invalidation(self):
        controller = await self.controller_with_experience()
        started, release = asyncio.Event(), asyncio.Event()
        async def generate(**kwargs):
            started.set()
            await release.wait()
            return response()
        self.model.generate.side_effect = generate
        run = controller.start(controller.create_session()["id"], "修改文件状态")
        await started.wait()
        record = controller.experiences.get()
        controller.experiences.transition(revision=record["revision"], state="inactive")
        release.set()
        await run.task
        self.assertEqual(run.experience["revision"], record["revision"])
        self.assertEqual(controller.experiences.get()["state"], "inactive")
        stopped = controller.experiences.get()
        controller.experiences.transition(revision=stopped["revision"], state="active",
                                          dependencies=dependency_versions(), checks=verify_mechanism(recipe()))
        changed = dependency_versions() | {"tools/edit.py": "changed"}
        with patch("agent_harness.web.controller.dependency_versions", return_value=changed):
            next_run = controller.start(controller.create_session()["id"], "修改文件状态")
            await next_run.task
        self.assertIsNone(next_run.experience)
        self.assertEqual(controller.experiences.get()["state"], "stale")

    async def test_experience_does_not_bypass_tool_permission(self):
        controller = await self.controller_with_experience()
        target = self.root / "note.txt"
        target.write_text("draft")
        self.model.generate.side_effect = [
            response(("edit", {"path": "note.txt", "old_text": "draft", "new_text": "ready"})),
            response(),
        ]
        run = controller.start(controller.create_session()["id"], "修改 note.txt")
        await self.wait_for(lambda: run.pending is not None)
        self.assertIsNotNone(run.experience)
        controller.approve(run.id, run.pending["id"], False)
        await run.task
        self.assertEqual(target.read_text(), "draft")
        self.assertIn("tool_denied", str(run.result.messages))

    async def test_api_ownership_revision_and_deleted_source_idempotence(self):
        controller = await self.controller_with_experience()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(controller, token="test")),
            base_url="http://127.0.0.1", headers={"Authorization": "Bearer test"}) as client:
            self.assertEqual((await client.get("/api/experiences", headers={"Authorization":"Bearer wrong"})).status_code, 401)
            self.assertEqual((await client.post("/api/experiences", json={"action":"delete","revision":2,"principal":"bob"})).status_code,400)
            record = (await client.get("/api/experiences")).json()["record"]
            self.assertEqual((await client.post("/api/experiences",json={"action":"stop","revision":1})).status_code,409)
            deleted = await client.post("/api/experiences",json={"action":"delete","revision":record["revision"]})
            self.assertEqual(deleted.json()["state"], "deleted")
            self.assertEqual((await client.post("/api/experiences",json={"action":"extract"})).json()["status"],"already_processed")
