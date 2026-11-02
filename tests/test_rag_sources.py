"""Source fidelity and filesystem boundaries, with original fictional text."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_harness.rag.sources import extract_units, load_corpus, html_article


class SourceTests(unittest.TestCase):
    def test_clause_keeps_list_and_chapter(self):
        units = extract_units("第一章 服务范围\n第一条 申请条件如下：\n1. 校内单位\n2. 指定负责人\n第二条 不接受个人。", kind="policy")
        self.assertEqual(len(units), 2)
        self.assertIn("2. 指定负责人", units[0][1])
        self.assertIn("第一章", units[0][0])
        self.assertIn("第二条", units[1][0])

    def test_policy_preamble_is_not_an_extra_clause(self):
        units = extract_units("Example policy\n第一章 范围\n第一条 条件。\n第二条 例外。", kind="policy")
        self.assertEqual(len(units), 2)

    def test_platform_and_faq_units_keep_order(self):
        text = "适用教工。\n一、浏览器\n1. 登录\n2. 验证\n二、移动端\n1. 安装\n2. CAS登录"
        units = extract_units(text, kind="procedure")
        self.assertEqual(len(units), 2)
        self.assertIn("适用教工", units[1][1])
        self.assertNotIn("CAS", units[0][1])
        self.assertIn("2. 验证", units[0][1])
        self.assertEqual(len(extract_units("1. 登录\n2. 扫码\n3. 提交口令", kind="procedure")), 1)

    def test_html_extracts_only_article_and_records_link_disagreement(self):
        text, warnings = html_article('<nav>Noise</nav><div class="v_news_content"><p>一、手机</p><p>使用<b>CAS</b>登录</p><img src="x"><p><a href="https://new.example/">https://old.example/</a></p></div>')
        self.assertNotIn("Noise", text)
        self.assertIn("使用CAS登录", text)
        self.assertTrue(warnings)
        with self.assertRaises(ValueError):
            html_article("<p>Missing article container</p>")

    def test_manifest_hash_and_path_boundaries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            content = "第一章 范围\n第一条 只接受单位申请。"
            (root / "source.txt").write_text(content)
            source = {"id": "P1", "title": "Example policy", "url": "https://example.org/policy", "file": "source.txt", "sha256": hashlib.sha256(content.encode()).hexdigest(), "kind": "policy"}
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"version": 1, "sources": [source]}))
            corpus = load_corpus(manifest)
            self.assertEqual(len(corpus.evidence), 1)
            self.assertIn("第一条", corpus.evidence[0].location)
            (root / "source.txt").write_text("changed")
            with self.assertRaises(ValueError):
                load_corpus(manifest)
            source["file"] = "../outside.txt"
            manifest.write_text(json.dumps({"version": 1, "sources": [source]}))
            with self.assertRaises(ValueError):
                load_corpus(manifest)
