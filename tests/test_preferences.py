"""Preference ownership, atomic changes, and per-run context through the UI runtime."""

import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.rag.versioned import VersionedKnowledge
from agent_harness.web.app import create_app
from agent_harness.web.controller import UIController, UIError
from agent_harness.web.preferences import PreferenceConflict, PreferenceSnapshot, PreferenceStore
from test_async_runtime import response
from test_rag_retrieval import corpus
from test_web_controller import UIControllerFixture


class PreferenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = PreferenceStore(self.root / "state", principal="alice", workspace=self.root)

    def change(self, **updates):
        data = dict(value="numbered_steps", revision=0, operation="one", origin="test-turn")
        return self.store.change(**(data | updates))

    def test_repeated_confirmation_and_reopen(self):
        first = self.change()
        self.assertEqual(self.change(), first)
        reopened = PreferenceStore(self.root / "state", principal="alice", workspace=self.root)
        self.assertEqual(reopened.read(), first)
        self.assertEqual(first.revision, 1)
        with self.assertRaises(PreferenceConflict):
            self.change(value="short_paragraphs")

    def test_stale_update_and_deletion_cannot_be_undone_by_old_proposal(self):
        self.change()
        self.change(value=None, revision=1, operation="delete")
        with self.assertRaises(PreferenceConflict):
            self.change(operation="stale")
        self.assertIsNone(self.store.read().procedure_format)
        self.assertEqual(self.store.read().revision, 2)

    def test_principal_and_workspace_isolation(self):
        self.change()
        for user, workspace in [("bob", self.root), ("alice", self.root / "other")]:
            other = PreferenceStore(self.root / "state", principal=user, workspace=workspace)
            self.assertEqual(other.read(), PreferenceSnapshot())
            self.assertEqual(other.history("session"), [])

    def test_transaction_failure_rolls_back_and_does_not_create_receipt(self):
        with closing(self.store._connect()) as db, db:
            db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.change()
        self.assertEqual(self.store.read(), PreferenceSnapshot())


class PreferenceUITests(UIControllerFixture, unittest.IsolatedAsyncioTestCase):
    async def propose(self):
        self.model.generate.side_effect = [
            response(("propose_preference", {"procedure_format": "numbered_steps"})), response(),
        ]
        key = self.controller.create_session()["id"]
        run = self.controller.start(key, "以后操作说明默认用编号步骤")
        await self.wait_for(lambda: run.pending is not None)
        return key, run, run.pending["id"]

    async def test_confirmation_commits_once_and_context_uses_next_run_snapshot(self):
        key, run, approval = await self.propose()
        self.assertEqual(self.controller.preferences.read().revision, 0)
        self.controller.approve(run.id, approval, True)
        self.controller.approve(run.id, approval, True)
        await run.task
        self.assertEqual(run.status, "completed")
        self.assertEqual(self.controller.preferences.read().revision, 1)
        self.assertEqual(run.preferences.revision, 0)
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        next_run = self.controller.start(key, "这次只给一句话")
        await next_run.task
        request = self.model.generate.call_args.kwargs["messages"]
        self.assertIn('"procedure_format":"numbered_steps"', request[0]["content"])
        self.assertEqual(next_run.preferences.revision, 1)
        self.assertNotIn("User presentation preferences", next_run.result.messages[0]["content"])
        restored = UIController(workspace=self.root, data_dir=self.root / "state", model_factory=self.models, registry=self.registry)
        self.addAsyncCleanup(restored.close)
        self.assertEqual(restored.preferences.read().revision, 1)
        restored.approve(run.id, approval, True)
        self.assertEqual(restored.preferences.read().revision, 1)
        history = restored.session(key)["preference_history"]
        self.assertEqual(history[0]["revision"], 1)

    async def test_deny_and_cancel_preserve_profile(self):
        for cancel in (False, True):
            _, run, approval = await self.propose()
            if cancel:
                self.controller.cancel(run.id)
            else:
                self.controller.approve(run.id, approval, False)
            await run.task
            self.assertEqual(self.controller.preferences.read().revision, 0)
            self.assertIsNone(run.pending)
            with self.assertRaises(UIError):
                self.controller.approve(run.id, approval, True)

    async def test_stale_proposal_and_storage_failure_remain_uncommitted(self):
        _, run, approval = await self.propose()
        with patch.object(self.controller.preferences, "change", side_effect=OSError("private path")):
            with self.assertRaises(UIError) as caught:
                self.controller.approve(run.id, approval, True)
            self.assertNotIn("private path", str(caught.exception))
        self.assertIsNotNone(run.pending)
        self.controller.preferences.change(value="short_paragraphs", revision=0, operation="manage", origin="management")
        with self.assertRaises(UIError):
            self.controller.approve(run.id, approval, True)
        self.controller.cancel(run.id)
        await run.task
        self.assertEqual(self.controller.preferences.read().procedure_format, "short_paragraphs")

    async def test_temporary_request_has_no_preference_tool_and_active_snapshot_stays_stable(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def generate(messages, **kwargs):
            self.assertNotIn("propose_preference", [tool["function"]["name"] for tool in kwargs["tools"]])
            started.set()
            await release.wait()
            return response()
        self.model.generate.side_effect = generate
        key = self.controller.create_session()["id"]
        run = self.controller.start(key, "这次用编号步骤")
        await started.wait()
        self.controller.preferences.change(value="numbered_steps", revision=0, operation="manage", origin="management")
        release.set()
        await run.task
        self.assertEqual(run.preferences.revision, 0)
        self.assertEqual(self.controller.preferences.read().revision, 1)

    async def test_management_api_rejects_client_owner_and_stale_writes(self):
        app = create_app(self.controller, token="test")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
                                     headers={"Authorization": "Bearer test"}) as client:
            change = dict(procedure_format="numbered_steps", revision=0, operation_id=uuid4().hex)
            self.assertEqual((await client.post("/api/preferences", json=change | {"principal": "bob"})).status_code, 400)
            self.assertEqual((await client.post("/api/preferences", json=change)).status_code, 200)
            self.assertEqual((await client.post("/api/preferences", json=change)).json()["revision"], 1)
            change["operation_id"] = uuid4().hex
            self.assertEqual((await client.post("/api/preferences", json=change)).status_code, 409)
            self.assertEqual((await client.get("/api/preferences", headers={"Authorization": "Bearer wrong"})).status_code, 401)
            bob = UIController(workspace=self.root, data_dir=self.root / "state", model_factory=self.models,
                               registry=self.registry, principal="bob")
            self.addAsyncCleanup(bob.close)
            self.assertEqual(bob.preferences.read().revision, 0)
            self.assertEqual(bob.sessions(), [])

    async def test_knowledge_answers_receive_preferences_and_keep_evidence_validation(self):
        from test_web_knowledge import answer, lookup
        self.controller = UIController(workspace=self.root, data_dir=self.root / "state",
            model_factory=self.models, registry=self.registry,
            knowledge=VersionedKnowledge("test", LocalKnowledge(corpus())))
        self.addAsyncCleanup(self.controller.close)
        self.controller.preferences.change(value="numbered_steps", revision=0, operation="manage", origin="management")
        self.model.generate.side_effect = [
            lookup(), answer(basis="knowledge", status="insufficient_evidence", text="No time limit.",
                             missing=["Processing time"]),
        ]
        key = self.controller.create_session()["id"]
        run = self.controller.start(key, "审批需要几天", "required")
        await run.task
        self.assertEqual(run.status, "completed")
        request = self.model.generate.call_args.kwargs["messages"]
        self.assertIn('"procedure_format":"numbered_steps"', request[0]["content"])
        self.assertEqual(self.controller.session(key)["knowledge_turns"][0]["structured_answer"]["status"], "insufficient_evidence")
        self.assertNotIn("User presentation preferences", run.result.messages[0]["content"])
        self.model.generate.side_effect = [lookup(), answer(basis="knowledge", citations=["Effffffffffffffff"])]
        rejected = self.controller.start(key, "审批需要几天", "required")
        await rejected.task
        self.assertEqual(rejected.failure_category, "invalid_citations")

    async def test_knowledge_chat_confirmation_uses_same_save_boundary(self):
        from test_web_knowledge import answer
        controller = UIController(workspace=self.root, data_dir=self.root / "knowledge-state",
            model_factory=self.models, registry=self.registry,
            knowledge=VersionedKnowledge("test", LocalKnowledge(corpus())))
        self.addAsyncCleanup(controller.close)
        self.model.generate.side_effect = [
            response(("propose_preference", {"procedure_format": "short_paragraphs"})),
            answer(text="Preference saved."),
        ]
        run = controller.start(controller.create_session()["id"], "以后操作说明默认用简短段落")
        await self.wait_for(lambda: run.pending is not None)
        self.assertEqual(controller.preferences.read().revision, 0)
        controller.approve(run.id, run.pending["id"], True)
        await run.task
        self.assertEqual(run.status, "completed")
        self.assertEqual(controller.preferences.read().procedure_format, "short_paragraphs")
        self.assertEqual(controller.session(run.session_id)["knowledge_turns"][0]["retrieval"]["status"], "not_requested")

    async def test_unsolicited_model_tool_cannot_create_a_proposal(self):
        self.model.generate.side_effect = [
            response(("propose_preference", {"procedure_format": "numbered_steps"})), response(),
        ]
        run = self.controller.start(self.controller.create_session()["id"], "解释办理流程")
        await run.task
        self.assertEqual(run.status, "completed")
        self.assertIsNone(run.preference_result)
        self.assertEqual(self.controller.preferences.read().revision, 0)
        self.assertIn("unknown_tool", str(run.result.messages))

    async def test_deleted_preference_with_local_question_keeps_knowledge_contract(self):
        from test_web_knowledge import answer, lookup
        controller = UIController(workspace=self.root, data_dir=self.root / "mixed-state",
            model_factory=self.models, registry=self.registry,
            knowledge=VersionedKnowledge("test", LocalKnowledge(corpus())))
        self.addAsyncCleanup(controller.close)
        controller.preferences.change(value="numbered_steps", revision=0, operation="save", origin="management")
        controller.preferences.change(value=None, revision=1, operation="delete", origin="management")
        self.model.generate.side_effect = [
            lookup("手机使用aTrust如何CAS登录"),
            answer(basis="knowledge", text="当前没有已保存的格式偏好。手机安装aTrust并选择CAS用户登录。",
                   citations=[corpus().evidence[2].id]),
        ]
        key = controller.create_session()["id"]
        run = controller.start(key, "请按当前已保存的偏好说明手机如何使用VPN；没有偏好就明确说明。")
        await run.task
        self.assertEqual(run.status, "completed")
        instructions = self.model.generate.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Discussing preferences does not remove the lookup and citation requirements", instructions)
        self.assertIn('"procedure_format":null', instructions)
        self.assertEqual(run.preferences.revision, 2)
        saved = controller.session(key)["knowledge_turns"][0]
        self.assertEqual(saved["structured_answer"]["citations"], [corpus().evidence[2].id])
