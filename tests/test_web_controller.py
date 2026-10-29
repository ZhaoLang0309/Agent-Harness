"""Offline UI ownership checks through the real async runtime."""

import asyncio
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from agent_harness.tool_registry import ToolArguments, ToolRegistry
from agent_harness.web.controller import UIController, UIError
from test_async_runtime import response
from agent_harness.tools.edit import EditArguments, edit
from test_stream_assembly import chunk
from test_stream_runtime import FakeStreamingModel


class UIControllerFixture:
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ToolRegistry()
        self.handler = Mock(return_value={"value": "observed"})
        self.registry.register(name="record", description="Record", arguments_model=ToolArguments)(self.handler)
        self.model = Mock(generate=AsyncMock(side_effect=[response(("record", {})), response()]))
        self.closed = 0

        @asynccontextmanager
        async def models():
            try:
                yield self.model
            finally:
                self.closed += 1

        self.models = models
        self.controller = UIController(workspace=self.root, data_dir=self.root / "state",
                                       model_factory=models, registry=self.registry)
        self.addAsyncCleanup(self.controller.close)

    async def wait_for(self, predicate):
        async with asyncio.timeout(2):
            while not predicate():
                await asyncio.sleep(0.01)


class UIControllerTests(UIControllerFixture, unittest.IsolatedAsyncioTestCase):
    async def test_stream_is_provisional_until_successful_completion(self):
        self.model = FakeStreamingModel([chunk({"content": "Hello"}), chunk(finish="stop")])
        self.controller.stream = True
        run = self.controller.start(self.controller.create_session()["id"], "Stream")
        await run.task
        self.assertEqual(run.text, "Hello")
        self.assertEqual(run.result.answer, "Hello")
        self.assertEqual(run.status, "completed")
        self.assertEqual(self.model.closed, 1)

    async def test_partial_stream_failure_is_not_saved_or_replayed(self):
        self.model = FakeStreamingModel([chunk({"content": "Partial"}), RuntimeError("private detail")])
        self.controller.stream = True
        session = self.controller.create_session()
        run = self.controller.start(session["id"], "Stream")
        await run.task
        self.assertEqual(run.text, "Partial")
        self.assertEqual(run.status, "error")
        self.assertEqual(self.model.opened, 1)
        self.assertEqual(self.model.closed, 1)
        self.assertEqual(self.controller.session(session["id"])["messages"], [])

    async def test_wrong_confirmation_cannot_release_actual_file_edit(self):
        path = self.root / "note.txt"
        path.write_text("original")
        self.controller.registry.register(name="edit", description="Edit", arguments_model=EditArguments)(edit)
        self.model.generate.side_effect = [response(("edit", {"path": "note.txt", "old_text": "original", "new_text": "changed"})), response()]
        run = self.controller.start(self.controller.create_session()["id"], "Edit note")
        await self.wait_for(lambda: run.pending is not None)
        with self.assertRaises(UIError):
            self.controller.approve(run.id, "wrong-approval", True)
        self.assertEqual(path.read_text(), "original")
        self.controller.approve(run.id, run.pending["id"], False)
        await run.task
        self.assertEqual(path.read_text(), "original")

    async def test_failed_persistence_preserves_previous_completed_history(self):
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        session = self.controller.create_session()
        first = self.controller.start(session["id"], "First")
        await first.task
        previous = self.controller.session(session["id"])["messages"]
        with patch("agent_harness.web.controller.save_session", side_effect=OSError("private path")):
            second = self.controller.start(session["id"], "Second")
            await second.task
        self.assertEqual(second.status, "error")
        self.assertEqual(self.controller.session(session["id"])["messages"], previous)
        self.assertNotIn("private path", str(second.snapshot()))

    async def test_cancel_approval_then_other_session_can_run(self):
        first, second = self.controller.create_session(), self.controller.create_session()
        run = self.controller.start(first["id"], "Observe")
        await self.wait_for(lambda: run.pending is not None)
        self.controller.cancel(run.id)
        await run.task
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        following = self.controller.start(second["id"], "Second")
        await following.task
        self.assertEqual(following.status, "completed")
        self.assertEqual(self.controller.session(first["id"])["messages"], [])

    async def test_approve_executes_and_persists_only_completed_history(self):
        session = self.controller.create_session()
        run = self.controller.start(session["id"], "Observe")
        await self.wait_for(lambda: run.pending is not None)
        self.handler.assert_not_called()
        self.controller.approve(run.id, run.pending["id"], True)
        await run.task
        self.assertEqual(run.status, "completed")
        self.handler.assert_called_once()
        self.assertEqual(self.closed, 1)
        restored = UIController(workspace=self.root, data_dir=self.root / "state",
                                model_factory=self.models, registry=self.registry)
        self.addAsyncCleanup(restored.close)
        self.assertEqual(restored.session(session["id"])["messages"][-1]["content"], "Done")

    async def test_denial_and_duplicate_confirmation_do_not_execute(self):
        session = self.controller.create_session()
        run = self.controller.start(session["id"], "Observe")
        await self.wait_for(lambda: run.pending is not None)
        approval_id = run.pending["id"]
        self.controller.approve(run.id, approval_id, False)
        with self.assertRaises(UIError):
            self.controller.approve(run.id, approval_id, True)
        await run.task
        self.handler.assert_not_called()
        self.assertIn("tool_denied", str(self.controller.session(session["id"])["messages"]))

    async def test_cancel_waiting_approval_invalidates_late_decision(self):
        session = self.controller.create_session()
        run = self.controller.start(session["id"], "Observe")
        await self.wait_for(lambda: run.pending is not None)
        approval_id = run.pending["id"]
        self.controller.cancel(run.id)
        with self.assertRaises(UIError):
            self.controller.approve(run.id, approval_id, True)
        await run.task
        self.assertEqual(run.status, "cancelled")
        self.handler.assert_not_called()
        self.assertEqual(self.controller.session(session["id"])["messages"], [])

    async def test_single_admission_and_session_isolation(self):
        first, second = self.controller.create_session(), self.controller.create_session()
        run = self.controller.start(first["id"], "Observe")
        with self.assertRaises(UIError):
            self.controller.start(second["id"], "Other")
        self.assertIsNone(self.controller.session(second["id"])["run"])
        self.controller.cancel(run.id)
        await run.task

    async def test_model_cancel_awaits_cleanup_and_shutdown_closes_owner(self):
        started, cleaned = asyncio.Event(), asyncio.Event()

        async def generate(*args, **kwargs):
            started.set()
            try:
                await asyncio.sleep(100)
            finally:
                cleaned.set()

        self.model.generate.side_effect = generate
        run = self.controller.start(self.controller.create_session()["id"], "Wait")
        await started.wait()
        await self.controller.close()
        self.assertTrue(cleaned.is_set())
        self.assertEqual(run.status, "cancelled")
        self.assertEqual(self.closed, 1)

    async def test_failure_hides_exception_detail_and_keeps_previous_history(self):
        self.model.generate.side_effect = RuntimeError("secret credential")
        session = self.controller.create_session()
        run = self.controller.start(session["id"], "Fail")
        await run.task
        state = self.controller.session(session["id"])
        self.assertEqual(run.status, "error")
        self.assertNotIn("secret credential", str(state))
        self.assertEqual(state["messages"], [])

    async def test_saved_history_is_partitioned_by_workspace(self):
        self.model.generate.side_effect = None
        self.model.generate.return_value = response()
        run = self.controller.start(self.controller.create_session()["id"], "First")
        await run.task
        other = self.root / "other"
        other.mkdir()
        isolated = UIController(workspace=other, data_dir=self.root / "state",
                                model_factory=self.models, registry=self.registry)
        self.addAsyncCleanup(isolated.close)
        self.assertEqual(isolated.sessions(), [])
