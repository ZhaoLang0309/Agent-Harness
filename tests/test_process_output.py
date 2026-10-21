import io
import os
import tracemalloc
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent_harness.process_output import BoundedTextCapture, ProcessOutputCollector


class BoundedTextCaptureTests(unittest.TestCase):
    def capture(self, chunks, limit):
        capture = BoundedTextCapture(max_chars=limit)
        for chunk in chunks:
            capture.feed(chunk)
        capture.finish()
        return capture

    def test_exact_limit_is_not_truncated_but_extra_character_is(self):
        for length in [0, 2, 3, 4]:
            with self.subTest(length=length):
                capture = self.capture([b"x" * length], 3)
                self.assertEqual(capture.text, "x" * min(length, 3))
                self.assertEqual(capture.truncated, length > 3)

    def test_zero_limit_discards_only_nonempty_output(self):
        self.assertFalse(self.capture([], 0).truncated)
        self.assertTrue(self.capture([b"x"], 0).truncated)

    def test_invalid_limits_are_rejected(self):
        for limit in [-1, True, False, 1.5, "3", None]:
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                BoundedTextCapture(max_chars=limit)

    def test_utf8_characters_can_span_arbitrary_chunks(self):
        data = "A中文🙂B".encode()
        capture = self.capture([bytes([byte]) for byte in data], 4)
        self.assertEqual(capture.text, "A中文🙂")
        self.assertTrue(capture.truncated)

    def test_newlines_match_text_stream_across_every_split(self):
        data = b"A\r\nB\rC\nD\r"
        expected = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8").read()
        for split in range(len(data) + 1):
            with self.subTest(split=split):
                capture = self.capture([data[:split], data[split:]], len(expected))
                self.assertEqual(capture.text, expected)
                self.assertFalse(capture.truncated)

    def test_eof_flushes_partial_utf8_and_pending_carriage_return(self):
        for data, expected in [(b"A\xe4", "A�"), (b"A\r", "A\n")]:
            with self.subTest(data=data):
                capture = self.capture([data], 10)
                self.assertEqual(capture.text, expected)

    def test_flush_can_be_the_first_character_beyond_limit(self):
        capture = BoundedTextCapture(max_chars=1)
        capture.feed(b"A\xe4")
        self.assertFalse(capture.truncated)
        capture.finish()
        self.assertEqual(capture.text, "A")
        self.assertTrue(capture.truncated)

    def test_finish_is_idempotent_and_feed_after_finish_fails(self):
        capture = self.capture([b"A\xe4"], 10)
        capture.finish()
        self.assertEqual(capture.text, "A�")
        with self.assertRaises(ValueError):
            capture.feed(b"B")

    def test_discarded_output_does_not_accumulate_in_memory(self):
        chunk = b"x" * 65_536
        capture = BoundedTextCapture(max_chars=20_000)
        self.assertFalse(tracemalloc.is_tracing(), "Memory check needs independent tracing.")
        tracemalloc.start()
        try:
            for _ in range(1024):
                capture.feed(chunk)
            capture.finish()
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(capture.text, "x" * 20_000)
        self.assertTrue(capture.truncated)
        self.assertLess(peak, 1_048_576)


@unittest.skipUnless(os.name == "posix", "Pipe selection requires POSIX.")
class ProcessOutputCollectorTests(unittest.TestCase):
    def setUp(self):
        self.writers = []
        streams = []
        for _ in range(2):
            read_fd, write_fd = os.pipe()
            streams.append(self.enterContext(os.fdopen(read_fd, "rb", buffering=0)))
            self.writers.append(write_fd)
        self.addCleanup(self.close_writers)
        self.process = SimpleNamespace(stdout=streams[0], stderr=streams[1])
        self.output = ProcessOutputCollector(process=self.process, max_chars=3)
        self.addCleanup(self.output.close)

    def close_writer(self, index):
        if self.writers[index] is not None:
            os.close(self.writers[index])
            self.writers[index] = None

    def close_writers(self):
        for index in range(2):
            self.close_writer(index)

    def drain_to_eof(self):
        for _ in range(10):
            if self.output.finished:
                break
            self.output.drain_once(timeout=0.01)
        self.assertTrue(self.output.finished)

    def test_both_streams_keep_independent_prefixes_and_drain_excess(self):
        os.write(self.writers[0], b"abcdef")
        os.write(self.writers[1], b"123456")
        self.close_writers()
        self.drain_to_eof()
        self.assertEqual(self.output.stdout.text, "abc")
        self.assertEqual(self.output.stderr.text, "123")
        self.assertTrue(self.output.stdout.truncated)
        self.assertTrue(self.output.stderr.truncated)

    def test_eof_finalizes_decoder_for_each_stream(self):
        os.write(self.writers[0], b"A\xe4")
        os.write(self.writers[1], b"B\r")
        self.close_writers()
        self.drain_to_eof()
        self.assertEqual(self.output.stdout.text, "A�")
        self.assertEqual(self.output.stderr.text, "B\n")

    def test_one_eof_does_not_finish_the_other_stream(self):
        self.close_writer(0)
        self.output.drain_once(timeout=0.01)
        self.assertFalse(self.output.finished)
        os.write(self.writers[1], b"OK")
        self.close_writer(1)
        self.drain_to_eof()
        self.assertEqual(self.output.stderr.text, "OK")

    def test_temporary_readiness_race_keeps_pipe_registered(self):
        os.write(self.writers[0], b"OK")
        with patch("agent_harness.process_output.os.read", side_effect=BlockingIOError):
            self.output.drain_once(timeout=0.01)
        self.close_writers()
        self.drain_to_eof()
        self.assertEqual(self.output.stdout.text, "OK")

    def test_read_errors_propagate(self):
        os.write(self.writers[0], b"OK")
        with patch("agent_harness.process_output.os.read", side_effect=OSError("read failed")):
            with self.assertRaisesRegex(OSError, "read failed"):
                self.output.drain_once(timeout=0.01)

    def test_closing_is_idempotent_and_does_not_claim_eof(self):
        self.output.close()
        self.output.close()
        self.assertFalse(self.output.finished)
        self.assertTrue(self.process.stdout.closed)
        self.assertTrue(self.process.stderr.closed)
        with self.assertRaises(RuntimeError):
            self.output.drain_once(timeout=0)

    def test_no_pipes_waits_without_busy_polling(self):
        self.close_writers()
        self.drain_to_eof()
        with patch("agent_harness.process_output.time.sleep") as sleep:
            self.output.drain_once(timeout=0.1)
        sleep.assert_called_once_with(0.1)

    def test_constructor_failure_closes_partially_registered_resources(self):
        self.output.close()
        streams = []
        for _ in range(2):
            read_fd, write_fd = os.pipe()
            streams.append(self.enterContext(os.fdopen(read_fd, "rb", buffering=0)))
            os.close(write_fd)
        process = SimpleNamespace(stdout=streams[0], stderr=streams[1])
        with patch("agent_harness.process_output.os.set_blocking", side_effect=[None, OSError("setup failed")]):
            with self.assertRaisesRegex(OSError, "setup failed"):
                ProcessOutputCollector(process=process, max_chars=3)
        self.assertTrue(all(stream.closed for stream in streams))


if __name__ == "__main__":
    unittest.main()
