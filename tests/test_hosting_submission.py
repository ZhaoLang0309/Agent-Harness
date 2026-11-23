from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_harness.hosting_handoff import HostingHandoffs
from agent_harness.hosting_submission import SimulatedHostingSubmission, SubmittedApplication, SubmitRequest


FIXTURE = Path(__file__).resolve().with_name("fixtures") / "gdut_hosting_submissions.json"
TEACHING = "demo-teaching-clerk"
SUBMISSION = "SUB-" + "a" * 32


class HostingSubmissionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.root = Path(root)
        self.business = SimulatedHostingSubmission.from_file(self.root, FIXTURE)
        self.request = SubmitRequest(draft_id="HD-0001", revision=1, submission_id=SUBMISSION, attempt=1)

    async def test_submit_and_receipt_are_idempotent(self):
        self.assertIsNone(await self.business.lookup_submission_receipt(SUBMISSION, TEACHING))
        first = await self.business.submit_hosting_draft(self.request, TEACHING)
        self.assertEqual(first.status, "accepted")
        self.assertEqual(first, await self.business.submit_hosting_draft(self.request, TEACHING))
        self.assertEqual(first, await self.business.lookup_submission_receipt(SUBMISSION, TEACHING))
        self.assertIsNone(await self.business.lookup_submission_receipt(SUBMISSION, "demo-research-clerk"))
        lookup = await self.business.lookup_hosting_application(first.application_number, TEACHING)
        self.assertEqual(lookup.record.status, "under_review")
        with closing(sqlite3.connect(self.business.path)) as db:
            payload = db.execute("SELECT payload FROM applications WHERE number=?",
                                 (first.application_number,)).fetchone()[0]
        application = SubmittedApplication.model_validate_json(payload)
        self.assertEqual(application.draft_at_submission.revision, first.revision)
        self.assertEqual(application.draft_at_submission.details["purpose"], "全校教学")

    async def test_authoritative_close_blocks_late_completion_and_allows_next_attempt(self):
        closed = self.business.close_unaccepted_attempt(self.request, TEACHING)
        self.assertEqual(closed.status, "not_accepted")
        self.assertEqual(closed, await self.business.submit_hosting_draft(self.request, TEACHING))
        accepted = await self.business.submit_hosting_draft(self.request.model_copy(update={"attempt": 2}), TEACHING)
        self.assertEqual(accepted.status, "accepted")
        self.assertEqual(accepted.attempt, 2)
        self.assertEqual(closed, await self.business.submit_hosting_draft(self.request, TEACHING))

    def test_preflight_checks_submission_permission_and_required_fields(self):
        self.assertEqual(self.business.prepare_hosting_submission("HD-0001", "demo-read-only").status, "denied")
        incomplete = self.business.prepare_hosting_submission("HD-0002", TEACHING)
        self.assertEqual(incomplete.status, "incomplete")
        self.assertIn("environment", incomplete.missing)

    async def test_shared_application_registration_is_atomic_with_receipt(self):
        handoffs = HostingHandoffs.from_file(self.root, FIXTURE.with_name("gdut_hosting_handoffs.json"))
        submission = SimulatedHostingSubmission.from_file(
            self.root, FIXTURE.with_name("gdut_hosting_workflow_drafts.json"), handoffs=handoffs)
        with patch.object(handoffs, "register_submission", side_effect=ValueError("Cannot register")):
            with self.assertRaises(ValueError):
                await submission.submit_hosting_draft(self.request, "E-101")
        with closing(sqlite3.connect(submission.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 0)
        receipt = await submission.submit_hosting_draft(self.request, "E-101")
        number = receipt.application_number
        self.assertEqual((await handoffs.lookup_hosting_application(number, "E-102")).status, "found")
        self.assertEqual((await handoffs.lookup_hosting_application(number, "E-103")).status, "not_found")
        preview = handoffs.prepare_handoff(number, "E-102", "确认进度", "E-101", session_id="test")
        self.assertEqual(preview.application_number, number)
