from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.hosting_handoff import HostingHandoffs, HandoffConflict, HandoffDenied, HandoffNotFound, recipient_from
from serve_hosting_handoffs import revoke_employee


FIXTURE = Path(__file__).resolve().with_name("fixtures") / "gdut_hosting_handoffs.json"
SENDER = "E-101"
RECIPIENT = "E-102"
OTHER = "E-103"


class HostingHandoffTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.service = HostingHandoffs.from_file(self.root, FIXTURE)

    def send(self, number="HT-1001"):
        preview = self.service.prepare_handoff(number, RECIPIENT, "确认上架计划", SENDER, session_id="test")
        return self.service.confirm_handoff(preview.id, SENDER, session_id="test")

    async def test_accept_once_and_read_with_recipient_identity(self):
        invitation = self.send()
        self.assertEqual(invitation.status, "pending")
        self.assertEqual(self.service.list_handoffs(SENDER)[0]["responsible"], SENDER)
        self.assertEqual(self.service.list_handoffs(OTHER), [])
        with self.assertRaises(HandoffNotFound):
            self.service.decide_handoff(invitation.id, "accept", OTHER)
        accepted = self.service.decide_handoff(invitation.id, "accept", RECIPIENT)
        self.assertEqual(accepted.status, "accepted")
        self.assertEqual(self.service.decide_handoff(invitation.id, "accept", RECIPIENT), accepted)
        self.assertEqual(self.service.list_handoffs(RECIPIENT)[0]["responsible"], RECIPIENT)
        self.assertEqual((await self.service.lookup_hosting_application("HT-1001", RECIPIENT)).status, "found")

    def test_decline_keeps_original_responsibility(self):
        invitation = self.send("HT-1002")
        self.service.decide_handoff(invitation.id, "decline", RECIPIENT, reason="暂时无法接手")
        status = self.service.list_handoffs(SENDER)[0]
        self.assertEqual((status["status"], status["responsible"], status["reason"]),
                         ("declined", SENDER, "暂时无法接手"))
        with self.assertRaises(HandoffConflict):
            self.service.decide_handoff(invitation.id, "accept", RECIPIENT)

    def test_requires_existing_authority_and_exact_employee_id(self):
        for number in ("HT-1003", "HT-1004"):
            with self.assertRaises(HandoffDenied):
                self.send(number)
        self.assertEqual(self.service.list_handoffs(RECIPIENT), [])
        self.assertIsNone(recipient_from("交给 E-1020"))
        self.assertIsNone(recipient_from("E-101 或 E-102"))
        self.assertEqual(recipient_from("交给员工 E-102"), RECIPIENT)

    def test_confirmation_rechecks_grants_and_allows_only_one_pending_invitation(self):
        first = self.service.prepare_handoff("HT-1001", RECIPIENT, "确认机房安排", SENDER, session_id="one")
        competing = self.service.prepare_handoff("HT-1001", RECIPIENT, "联系网络中心", SENDER, session_id="two")
        self.service.confirm_handoff(first.id, SENDER, session_id="one")
        with self.assertRaises(HandoffConflict):
            self.service.confirm_handoff(competing.id, SENDER, session_id="two")
        self.assertEqual([row["id"] for row in self.service.list_handoffs(RECIPIENT)], [first.id])

        revoked = self.service.prepare_handoff("HT-1005", RECIPIENT, "确认机房安排", SENDER, session_id="test")
        revoke_employee(self.service, "HT-1005", RECIPIENT)
        with self.assertRaises(HandoffDenied):
            self.service.confirm_handoff(revoked.id, SENDER, session_id="test")
        self.assertEqual([row["id"] for row in self.service.list_handoffs(RECIPIENT)], [first.id])
