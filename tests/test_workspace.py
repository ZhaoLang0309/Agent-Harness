import unittest
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_harness.error import WorkspaceConflictError
from agent_harness.tool_registry import ToolContext
from agent_harness.tools.read import ReadArguments, read
from agent_harness.workspace import (
    ensure_file_unchanged, resolve_workspace_file, write_atomic_text,
)


class WorkspaceFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.context = ToolContext(workspace=self.workspace)
        self.file = self.workspace / "sample.txt"
        self.file.write_text("first\nsecond\nthird\nfourth\n", encoding="utf-8")
        self.outside = self.root / "outside.txt"
        self.outside.write_text("outside", encoding="utf-8")

    def test_resolves_existing_relative_file(self) -> None:
        self.assertEqual(resolve_workspace_file(self.context, "sample.txt"), self.file)
        (self.workspace / "sub").mkdir()
        self.assertEqual(resolve_workspace_file(self.context, "sub/../sample.txt"), self.file)

    def test_rejects_invalid_path_values(self) -> None:
        for path in [None, 1, "", " \t"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                resolve_workspace_file(self.context, path)

    def test_rejects_absolute_path_even_inside_workspace(self) -> None:
        with self.assertRaisesRegex(ValueError, "relative"):
            resolve_workspace_file(self.context, str(self.file))

    def test_missing_file_raises_without_creating_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            resolve_workspace_file(self.context, "missing.txt")
        self.assertFalse((self.workspace / "missing.txt").exists())

    def test_rejects_directory(self) -> None:
        with self.assertRaisesRegex(ValueError, "regular file"):
            resolve_workspace_file(self.context, ".")

    def test_rejects_parent_traversal(self) -> None:
        with self.assertRaisesRegex(ValueError, "escapes"):
            resolve_workspace_file(self.context, "../outside.txt")

    def test_rejects_external_symlink_but_resolves_internal_symlink(self) -> None:
        (self.workspace / "external.txt").symlink_to(self.outside)
        (self.workspace / "internal.txt").symlink_to(self.file)
        with self.assertRaisesRegex(ValueError, "escapes"):
            resolve_workspace_file(self.context, "external.txt")
        self.assertEqual(resolve_workspace_file(self.context, "internal.txt"), self.file)

    def test_read_retains_numbered_pagination(self) -> None:
        result = read(self.context, ReadArguments(path="sample.txt", offset=2, limit=2))
        self.assertEqual(result, {
            "path": "sample.txt", "offset": 2, "line_count": 2,
            "content": "2: second\n3: third", "has_more_lines": True,
            "content_truncated": False,
        })
        final_page = read(self.context, ReadArguments(path="sample.txt", offset=4, limit=2))
        self.assertEqual(final_page["content"], "4: fourth")
        self.assertFalse(final_page["has_more_lines"])
        beyond_end = read(self.context, ReadArguments(path="sample.txt", offset=10, limit=2))
        self.assertEqual(beyond_end["line_count"], 0)
        self.assertEqual(beyond_end["content"], "")
        self.assertFalse(beyond_end["has_more_lines"])

    def test_read_validates_pagination(self) -> None:
        for values in [{"offset": True}, {"offset": 0}, {"limit": False},
                       {"limit": 0}, {"limit": 501}]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                read(self.context, ReadArguments(path="sample.txt", **values))

    def test_read_uses_shared_path_checks(self) -> None:
        for path in ["../outside.txt", str(self.file), "."]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                read(self.context, ReadArguments(path=path))

    def test_read_reports_truncated_content(self) -> None:
        self.file.write_text("x" * 20_001, encoding="utf-8")
        result = read(self.context, ReadArguments(path="sample.txt"))
        self.assertEqual(len(result["content"]), 20_000)
        self.assertTrue(result["content_truncated"])
        self.assertFalse(result["has_more_lines"])


class FileVersionCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.target = self.workspace / "sample.txt"

    def test_matching_content_returns_none_without_writing(self) -> None:
        for content in ["", "hello\n", "first\r\n你好\r\n", "last\r"]:
            with self.subTest(content=content):
                original = content.encode("utf-8")
                self.target.write_bytes(original)
                self.assertIsNone(ensure_file_unchanged(self.target, content))
                self.assertEqual(self.target.read_bytes(), original)

    def test_changed_content_or_newlines_raises_conflict_error(self) -> None:
        for current, expected in [(b"new content", "old content"), (b"first\r\n", "first\n")]:
            with self.subTest(current=current, expected=expected):
                self.target.write_bytes(current)
                try:
                    with self.assertRaisesRegex(WorkspaceConflictError, "File changed after it was read"):
                        ensure_file_unchanged(self.target, expected)
                finally:
                    self.assertEqual(self.target.read_bytes(), current)

    def test_missing_file_raises_without_creating_file(self) -> None:
        with self.assertRaises(FileNotFoundError):
            ensure_file_unchanged(self.target, "old content")
        self.assertFalse(self.target.exists())

    def test_read_error_propagates(self) -> None:
        self.target.write_bytes(b"original")
        with patch.object(Path, "open", side_effect=PermissionError("Read denied")):
            with self.assertRaisesRegex(PermissionError, "Read denied"):
                ensure_file_unchanged(self.target, "original")
        self.assertEqual(self.target.read_bytes(), b"original")

    def test_invalid_utf8_propagates_without_changing_file(self) -> None:
        self.target.write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            ensure_file_unchanged(self.target, "original")
        self.assertEqual(self.target.read_bytes(), b"\xff")


class AtomicTextWriteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workspace = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.target = self.workspace / "sample.txt"
        self.original = b"original\r\ncontent\r\n"
        self.target.write_bytes(self.original)
        self.target.chmod(0o640)

    def assert_no_temporary_files(self) -> None:
        self.assertEqual(list(self.workspace.iterdir()), [self.target])

    def test_expected_content_must_be_passed_by_keyword(self) -> None:
        with self.assertRaises(TypeError):
            write_atomic_text(self.target, "replacement", self.original.decode("utf-8"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_replaces_content_preserving_newlines_and_permissions(self) -> None:
        content = "first\r\n你好\nlast\r"
        write_atomic_text(self.target, content, expected_content=self.original.decode("utf-8"))
        self.assertEqual(self.target.read_bytes(), content.encode("utf-8"))
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assert_no_temporary_files()

    def test_can_write_empty_content(self) -> None:
        write_atomic_text(self.target, "", expected_content=self.original.decode("utf-8"))
        self.assertEqual(self.target.read_bytes(), b"")
        self.assert_no_temporary_files()

    def test_external_change_before_check_is_preserved_and_replace_is_skipped(self) -> None:
        external_content = b"external update\r\n"
        expected = self.original.decode("utf-8")

        def change_then_check(target, expected_content):
            self.assertEqual(target, self.target)
            self.assertEqual(expected_content, expected)
            temporary_files = [path for path in self.workspace.iterdir() if path != self.target]
            self.assertEqual(len(temporary_files), 1)
            self.assertEqual(temporary_files[0].read_bytes(), b"agent update\r\n")
            self.assertEqual(stat.S_IMODE(temporary_files[0].stat().st_mode), 0o640)
            target.write_bytes(external_content)
            ensure_file_unchanged(target, expected_content)

        with patch("agent_harness.workspace.ensure_file_unchanged", side_effect=change_then_check) as check:
            with patch("agent_harness.workspace.os.replace") as replace:
                with self.assertRaisesRegex(OSError, "File changed"):
                    write_atomic_text(self.target, "agent update\r\n", expected_content=expected)
                replace.assert_not_called()
        check.assert_called_once_with(target=self.target, expected_content=expected)
        self.assertEqual(self.target.read_bytes(), external_content)
        self.assert_no_temporary_files()

    def test_stale_newline_snapshot_rejects_write_and_cleans_temporary_file(self) -> None:
        with patch("agent_harness.workspace.os.replace") as replace:
            with self.assertRaisesRegex(OSError, "File changed"):
                write_atomic_text(self.target, "replacement", expected_content="original\ncontent\n")
            replace.assert_not_called()
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_deletion_before_check_does_not_recreate_target(self) -> None:
        def delete_then_check(target, expected_content):
            target.unlink()
            ensure_file_unchanged(target, expected_content)

        with patch("agent_harness.workspace.ensure_file_unchanged", side_effect=delete_then_check):
            with patch("agent_harness.workspace.os.replace") as replace:
                with self.assertRaises(FileNotFoundError):
                    write_atomic_text(self.target, "replacement", expected_content=self.original.decode("utf-8"))
                replace.assert_not_called()
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_encoding_failure_preserves_original_and_cleans_temporary_file(self) -> None:
        with self.assertRaises(UnicodeEncodeError):
            write_atomic_text(self.target, "invalid surrogate: \ud800", expected_content=self.original.decode("utf-8"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o640)
        self.assert_no_temporary_files()

    def test_replacement_failure_preserves_original_and_cleans_temporary_file(self) -> None:
        sources = []

        def fail_replace(source, target):
            self.assertEqual(source.parent, self.target.parent)
            self.assertEqual(target, self.target)
            self.assertEqual(source.read_bytes(), b"replacement\r\n")
            self.assertEqual(self.target.read_bytes(), self.original)
            sources.append(source)
            raise PermissionError("Replacement denied")

        with patch("agent_harness.workspace.os.replace", side_effect=fail_replace) as replace:
            with self.assertRaisesRegex(PermissionError, "Replacement denied"):
                write_atomic_text(self.target, "replacement\r\n", expected_content=self.original.decode("utf-8"))
        replace.assert_called_once()
        self.assertFalse(sources[0].exists())
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_no_temporary_files()

    def test_missing_target_creates_no_files(self) -> None:
        with self.assertRaises(FileNotFoundError):
            write_atomic_text(self.workspace / "missing.txt", "replacement", expected_content="old content")
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assert_no_temporary_files()


if __name__ == "__main__":
    unittest.main()
