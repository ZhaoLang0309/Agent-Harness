"""Range integrity and publication checks with fake HTTP transfers only."""

import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "download_bge_m3", Path(__file__).resolve().parents[1] / "examples/download_bge_m3.py")
DOWNLOAD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DOWNLOAD)


class DownloadTests(unittest.TestCase):
    payload = b"official-test-bytes"

    def test_sources_pin_immutable_revisions_and_identical_expected_files(self):
        url = DOWNLOAD.download_url("modelscope", "1_Pooling/config.json")
        self.assertIn(DOWNLOAD.MODELSCOPE_REVISION, url)
        self.assertNotIn("master", url)
        self.assertIn("FilePath=1_Pooling%2Fconfig.json", url)
        self.assertIn(DOWNLOAD.REVISION, DOWNLOAD.download_url("huggingface", "config.json"))
        self.assertEqual(set(DOWNLOAD.FILES), set(DOWNLOAD.EXPECTED_HASHES))
        self.assertEqual(DOWNLOAD.EXPECTED_HASHES["pytorch_model.bin"], DOWNLOAD.WEIGHT_SHA256)

    def transfer(self, args, **kwargs):
        start, end = map(int, args[args.index("--range") + 1].split("-"))
        Path(args[args.index("--output") + 1]).write_bytes(self.payload[start:end + 1])
        Path(args[args.index("--dump-header") + 1]).write_text(
            f"HTTP/1.1 206 Partial Content\r\nContent-Range: bytes {start}-{end}/{len(self.payload)}\r\n")

    def test_ranges_are_assembled_in_order_and_verified_before_publication(self):
        with TemporaryDirectory() as directory, patch.object(DOWNLOAD, "RANGE_BYTES", 5), \
                patch.object(DOWNLOAD, "WEIGHT_SHA256", hashlib.sha256(self.payload).hexdigest()), \
                patch.object(DOWNLOAD.subprocess, "run", side_effect=self.transfer) as transfer:
            path = Path(directory) / "weights"
            DOWNLOAD.download_ranges("https://example.invalid/pinned", path, size=len(self.payload), workers=2)
            self.assertEqual(path.read_bytes(), self.payload)
            self.assertEqual(transfer.call_count, 4)
            self.assertIn("--retry-all-errors", transfer.call_args.args[0])
            self.assertFalse(path.with_name("weights.ranges").exists())

    def test_wrong_content_range_is_rejected_without_replacing_existing_file(self):
        def wrong(args, **kwargs):
            self.transfer(args, **kwargs)
            Path(args[args.index("--dump-header") + 1]).write_text("HTTP/1.1 200 OK\r\n")

        with TemporaryDirectory() as directory, patch.object(DOWNLOAD, "RANGE_BYTES", 5), \
                patch.object(DOWNLOAD.subprocess, "run", side_effect=wrong):
            path = Path(directory) / "weights"
            path.write_bytes(b"previous")
            with self.assertRaisesRegex(ValueError, "range"):
                DOWNLOAD.download_ranges("https://example.invalid/pinned", path, size=len(self.payload), workers=2)
            self.assertEqual(path.read_bytes(), b"previous")

    def test_wrong_full_digest_is_rejected_even_when_every_range_matches(self):
        with TemporaryDirectory() as directory, patch.object(DOWNLOAD, "RANGE_BYTES", 5), \
                patch.object(DOWNLOAD.subprocess, "run", side_effect=self.transfer):
            path = Path(directory) / "weights"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                DOWNLOAD.download_ranges("https://example.invalid/pinned", path, size=len(self.payload), workers=2)
            self.assertFalse(path.exists())
