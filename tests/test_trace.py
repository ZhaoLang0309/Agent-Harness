import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from agent_harness.event import ModelRequestEvent, ModelResponseEvent, RunFinishedEvent
from agent_harness.trace import JsonlTraceWriter, serialize_agent_event
from agent_harness.usage import RunUsage


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "trace.jsonl"

    def writer(self):
        writer = JsonlTraceWriter(self.path)
        self.addCleanup(writer.close)
        return writer

    def test_append_preserves_records_and_flushes_before_close(self):
        first = ModelRequestEvent("运行一", 1)
        writer = self.writer()
        writer(first)
        before = self.path.read_bytes()
        self.assertTrue(before.endswith(b"\n"))
        self.assertIn("运行一", before.decode("utf-8"))
        writer.close()
        writer = self.writer()
        writer(ModelResponseEvent("运行一", 1, 0.1))
        after = self.path.read_bytes()
        self.assertTrue(after.startswith(before))
        records = [json.loads(line) for line in after.decode("utf-8").splitlines()]
        self.assertEqual([record["kind"] for record in records], ["model_request", "model_response"])
        self.assertIsNone(records[1]["total_tokens"])

    def test_empty_file_and_repeated_close_are_allowed(self):
        self.path.touch()
        writer = self.writer()
        writer(ModelRequestEvent("run", 1))
        writer.close()
        writer.close()

    def test_invalid_tail_is_rejected_without_changing_existing_bytes(self):
        original = b'{"kind":"old"}'
        self.path.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "Trace file must end with.*newline before appending"):
            JsonlTraceWriter(self.path)
        self.assertEqual(self.path.read_bytes(), original)

    def test_missing_parent_is_not_created(self):
        path = self.path.parent / "missing" / "trace.jsonl"
        with self.assertRaises(FileNotFoundError):
            JsonlTraceWriter(path)
        self.assertFalse(path.parent.exists())

    def test_finished_usage_is_json_object_and_legacy_usage_is_null(self):
        for usage in [None, RunUsage(missing_calls=1)]:
            with self.subTest(usage=usage):
                payload = json.loads(serialize_agent_event(RunFinishedEvent("run", 1, "completed", usage=usage)))
                self.assertEqual(payload["usage"], None if usage is None else usage.model_dump())

    def test_serialization_failure_happens_before_any_write(self):
        writer = self.writer()
        with self.assertRaises(ValueError):
            writer(ModelResponseEvent("run", 1, float("nan")))
        self.assertEqual(self.path.read_bytes(), b"")

    def test_write_flush_and_close_errors_propagate(self):
        for operation in ["write", "flush", "close"]:
            with self.subTest(operation=operation):
                writer = self.writer()
                writer.close()
                stream = Mock()
                getattr(stream, operation).side_effect = OSError("Storage failed")
                writer._stream = stream
                try:
                    with self.assertRaisesRegex(OSError, "Storage failed"):
                        if operation == "close":
                            writer.close()
                        else:
                            writer(ModelRequestEvent("run", 1))
                finally:
                    getattr(stream, operation).side_effect = None
