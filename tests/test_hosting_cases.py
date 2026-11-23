from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.cases import CaseStore, CaseSelection, PendingCaseRead, TurnReference, explicit_case_save
from agent_harness.web.knowledge import load_knowledge_session, save_knowledge_session


class HostingCasesTests(unittest.TestCase):
    def test_save_is_idempotent_and_isolated_by_owner(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = CaseStore(root, scope="teaching")
            reference = TurnReference(session_id="1" * 32, turn_id="2" * 32)
            original = store.save("HT-1001", follow_up="确认上架安排", lookup=reference)
            reopened = CaseStore(root, scope="teaching")
            self.assertEqual(reopened.save("HT-1001"), original)
            updated = reopened.save("HT-1001", follow_up="确认安装日期")
            self.assertEqual(updated.follow_up, "确认安装日期")
            self.assertEqual(updated.lookup, reference)
            other = CaseStore(root, scope="research")
            self.assertIsNone(other.get("HT-1001"))
            other.save("HT-1001", follow_up="独立事项")
            self.assertEqual(store.get("HT-1001"), updated)

    def test_selection_can_keep_a_different_retry_target(self):
        pending = PendingCaseRead(action="case_switch", application_number="HT-1002")
        state = CaseSelection(active_number="HT-1001", pending=pending)
        self.assertEqual(CaseSelection.model_validate_json(state.model_dump_json()), state)
        self.assertIsNone(CaseSelection().active_number)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text('{"session": null, "knowledge_turns": []}')
            self.assertEqual(load_knowledge_session(path), (None, [], None))
            save_knowledge_session(path, None, [], case_selection=state)
            self.assertEqual(load_knowledge_session(path), (None, [], state))

    def test_save_requires_an_explicit_request(self):
        self.assertTrue(explicit_case_save("请帮我保存 HT-1001"))
        self.assertTrue(explicit_case_save("保存这项，下次确认上架安排。"))
        self.assertFalse(explicit_case_save("保存申请需要什么信息？"))
        self.assertFalse(explicit_case_save("解释一下「保存这项」是什么意思。"))
