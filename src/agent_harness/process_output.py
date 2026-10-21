import io
import os
import codecs
import subprocess
import selectors
import time

READ_CHUNK_BYTES = 65_536

class BoundedTextCapture:
    def __init__(self, *, max_chars: int):
        if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 0:
            raise ValueError("max_chars must be a non-negative integer")

        self._max_chars = max_chars
        self._chunks: list[str] = []
        self._retained_len = 0
        self._truncated = False
        self._finished = False

        decoder = codecs.getincrementaldecoder('utf-8')('replace')

        self._decoder = io.IncrementalNewlineDecoder(decoder, translate=True)

    def feed(self, chunk: bytes) -> None:
        if self._finished:
            raise ValueError("Cannot feed after finish()")

        self._append_text(self._decoder.decode(chunk, final=False))

    def finish(self) -> None:
        if self._finished:
            return

        self._append_text(self._decoder.decode(b"", final=True))
        self._finished = True

    def _append_text(self, text: str) -> None:
        allowed = self._max_chars - self._retained_len

        if len(text) > allowed:
            self._truncated = True

        if text and allowed > 0:
            retained = text[:allowed]
            self._chunks.append(retained)
            self._retained_len += len(retained)

    @property
    def text(self) -> str:
        return "".join(self._chunks)

    @property
    def truncated(self) -> bool:
        return self._truncated

class ProcessOutputCollector:
    def __init__(
            self,
            *,
            process: subprocess.Popen[bytes],
            max_chars: int
    ):
        if process.stdout is None or process.stderr is None:
            raise ValueError("Both stdout and stderr must be pipes.")
        self.stdout = BoundedTextCapture(max_chars=max_chars)
        self.stderr = BoundedTextCapture(max_chars=max_chars)

        self._streams = (process.stdout, process.stderr)
        self._selector = selectors.DefaultSelector()
        self._remaining_streams = 2
        self._closed = False

        try:
            for stream, capture in (
                (process.stdout, self.stdout),
                (process.stderr, self.stderr)
            ):
                os.set_blocking(stream.fileno(), False)
                self._selector.register(
                    stream,
                    selectors.EVENT_READ,
                    capture
                )
        except BaseException:
            self.close()
            raise

    @property
    def finished(self) -> bool:
        return self._remaining_streams == 0

    def drain_once(self, *, timeout: float) -> None:
        if self._closed:
            raise RuntimeError("Output collector is closed.")

        if self.finished:
            time.sleep(timeout)
            return

        for key, _ in self._selector.select(timeout):
            stream = key.fileobj
            capture: BoundedTextCapture = key.data

            try:
                chunk = os.read(stream.fileno(), READ_CHUNK_BYTES)
            except BlockingIOError:
                continue

            if chunk:
                capture.feed(chunk=chunk)
                continue

            self._selector.unregister(stream)
            capture.finish()
            stream.close()
            self._remaining_streams -= 1

    def close(self) -> None:
        if self._closed:
            return

        self._closed = True
        try:
            self._selector.close()
        finally:
            try:
                self._streams[0].close()
            finally:
                self._streams[1].close()
