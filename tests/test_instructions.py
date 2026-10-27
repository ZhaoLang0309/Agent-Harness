"""Explicit instruction loading never discovers or executes referenced content."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_harness.instructions import load_instructions


class InstructionsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "one.md").write_text("First instruction.\n", encoding="utf-8")
        (self.root / "two.md").write_text("Second instruction.\n", encoding="utf-8")

    def load(self, files=(), **kwargs):
        return load_instructions(workspace=self.root, base_prompt="System", paths=files, **kwargs)

    def test_empty_selection_preserves_prompt(self):
        self.assertEqual(self.load(), "System")

    def test_order_and_relative_reference_base_are_visible(self):
        prompt = self.load([Path("two.md"), Path("one.md")])
        self.assertLess(prompt.index("Second instruction."), prompt.index("First instruction."))
        self.assertIn("one.md", prompt)
        self.assertEqual(self.load([Path("one.md")]), self.load([self.root / "one.md"]))

    def test_missing_and_blank_files_fail(self):
        (self.root / "empty.md").write_text("  ")
        for name in ["missing.md", "empty.md"]:
            with self.subTest(name=name), self.assertRaises((ValueError, OSError)):
                self.load([Path(name)])

    def test_directory_and_duplicate_paths_fail(self):
        for files in [[Path(".")], [Path("one.md"), self.root / "one.md"]]:
            with self.subTest(files=files), self.assertRaises((ValueError, OSError)):
                self.load(files)

    def test_utf8_size_is_aggregate_bytes_and_read_is_bounded(self):
        (self.root / "unicode.md").write_text("你好", encoding="utf-8")
        self.assertIn("你好", self.load([Path("unicode.md")], max_bytes=6))
        for files, limit in [([Path("unicode.md")], 5), ([Path("one.md"), Path("two.md")], 25)]:
            with self.subTest(files=files), self.assertRaises(ValueError):
                self.load(files, max_bytes=limit)

    def test_outside_and_symlink_escape_fail(self):
        with TemporaryDirectory() as other:
            external = Path(other) / "outside.md"
            external.write_text("Outside")
            (self.root / "link.md").symlink_to(external)
            for file in [external, Path("link.md"), Path("../outside.md")]:
                with self.subTest(file=file), self.assertRaises((ValueError, OSError)):
                    self.load([file])

    def test_references_and_commands_stay_literal(self):
        text = "Read [missing](missing.md). Run $(touch sentinel)."
        (self.root / "one.md").write_text(text)
        self.assertIn(text, self.load([Path("one.md")]))
        self.assertFalse((self.root / "sentinel").exists())

    def test_invalid_encoding_and_limits_fail(self):
        (self.root / "bad.md").write_bytes(b"\xff")
        with self.assertRaises(UnicodeError):
            self.load([Path("bad.md")])
        for limit in [0, -1, True]:
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.load(max_bytes=limit)
