"""Real lexical retrieval and bounded evidence assembly, without model APIs."""

from threading import Event
import unittest

from agent_harness.rag.schema import Corpus, Evidence
from agent_harness.rag.retrieval import LocalKnowledge


def corpus():
    def item(n, title, location, text):
        return Evidence(id=f"E{n:016x}", source_id=f"S{n}", title=title, location=location,
                        text=text, url="https://example.org/source", version="0" * 64)
    return Corpus("test", (
        item(1, "VPN本地登录FAQ", "误删令牌", "误删令牌后先联系服务台解绑，然后重新绑定。"),
        item(2, "VPN首次绑定", "首次绑定", "首次使用动态令牌需要扫码绑定，再输入六位动态口令。"),
        item(3, "VPN教工说明", "移动端", "手机安装aTrust，选择CAS用户登录。"),
        item(4, "服务器托管办法", "申请材料", "提交服务器的品牌、型号、功率以及管理员联系方式。"),
    ))


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = LocalKnowledge(corpus())

    def test_real_chinese_and_latin_terms(self):
        hits = self.knowledge.search("手机使用aTrust如何CAS登录")
        self.assertEqual(hits[0].evidence.location, "移动端")
        self.assertGreater(hits[0].score, 0)
        self.assertEqual(self.knowledge.search("xyzunmatched"), ())

    def test_budget_omits_whole_units_and_references_only_admitted_ids(self):
        result = self.knowledge.prepare("VPN令牌误删首次绑定", max_reference_tokens=300)
        self.assertTrue(result.admitted)
        self.assertIn("解绑", result.reference_text)
        for unit in result.admitted:
            self.assertIn(unit.id, result.reference_text)
        tiny = self.knowledge.prepare("服务器申请材料", max_reference_tokens=100)
        self.assertEqual(tiny.admitted, ())
        self.assertTrue(tiny.omitted)
        self.assertNotIn("品牌", tiny.reference_text)

    def test_budget_smaller_than_empty_envelope_is_rejected(self):
        with self.assertRaises(ValueError):
            self.knowledge.prepare("VPN", max_reference_tokens=1)

    def test_cancel_is_distinct_from_empty(self):
        signal = Event()
        signal.set()
        with self.assertRaises(InterruptedError):
            self.knowledge.prepare("anything", cancel_event=signal)

    def test_invalid_citation_is_not_resolved(self):
        result = self.knowledge.prepare("VPN令牌")
        check = result.citations("Do this [Effffffffffffffff] [E0000000000000001]")
        self.assertIn("Effffffffffffffff", check["unknown"])
