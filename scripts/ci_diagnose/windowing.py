"""Large-log head+tail windowing and original line-number mapping."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 2_000_000
# A long Actions log fails at the end. Keep the start and the end so an
# early setup line and the real compiler error both stay inside the cap.
HEAD_KEEP = 262_144
OMITTED_MIDDLE = b"\n[ci-doctor omitted middle of log]\n"


@dataclass(frozen=True)
class LogSpan:
    """Text that was actually scored.

    ``tail_window_line`` is the 1-based line in this text where the kept tail
    starts. ``tail_log_line`` is that same line's number in the original log.
    Head lines keep their original numbers. The omission marker has neither.
    """

    text: str
    truncated: bool
    tail_window_line: int | None = None
    tail_log_line: int | None = None

    def log_line(self, window_line: int, line_text: str = "") -> int | None:
        if "ci-doctor omitted middle of log" in line_text:
            return None
        if (
            self.truncated
            and self.tail_window_line is not None
            and self.tail_log_line is not None
            and window_line >= self.tail_window_line
        ):
            return self.tail_log_line + (window_line - self.tail_window_line)
        if self.truncated and self.tail_window_line is not None:
            if window_line >= self.tail_window_line - 1 and not line_text.strip():
                return None
        return window_line


def _split_lf_lines(text: str) -> list[str]:
    """Split on LF only so CR progress bars do not shift 1-based line numbers."""
    if not text:
        return []
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _finish_window(head: bytes, tail: bytes, total_newlines: int) -> tuple[bytes, int]:
    """Join head and tail. Return the window and the original line of the tail."""
    newline = head.rfind(b"\n")
    if newline >= 0:
        head = head[: newline + 1]
    newline = tail.find(b"\n")
    if newline >= 0:
        tail = tail[newline + 1 :]
    window = head + OMITTED_MIDDLE + tail
    if len(window) > MAX_BYTES:
        window = window[:MAX_BYTES]
    before = total_newlines - tail.count(b"\n")
    return window, before + 1


def _window_bytes(raw: bytes) -> tuple[bytes, bool, int | None]:
    if len(raw) <= MAX_BYTES:
        return raw, False, None
    tail_keep = MAX_BYTES - HEAD_KEEP - len(OMITTED_MIDDLE)
    if tail_keep < 1024:
        tail_keep = MAX_BYTES // 2
    head = raw[: MAX_BYTES - tail_keep - len(OMITTED_MIDDLE)]
    tail = raw[-tail_keep:]
    window, tail_log_line = _finish_window(head, tail, raw.count(b"\n"))
    return window, True, tail_log_line


def _span_from_window(window: bytes, truncated: bool, tail_log_line: int | None) -> LogSpan:
    text = window.decode("utf-8", errors="replace")
    if not truncated or tail_log_line is None:
        return LogSpan(text, truncated, None, None)
    tail_window_line = None
    for index, line in enumerate(_split_lf_lines(text), start=1):
        if "ci-doctor omitted middle of log" in line:
            tail_window_line = index + 1
            break
    return LogSpan(text, True, tail_window_line, tail_log_line)


def _tail_window_line(head_kept: str) -> int:
    """1-based window line of the first kept tail line."""
    return head_kept.count("\n") + 3


def _window_ascii(text: str) -> LogSpan:
    """Window an ASCII log without encoding a second full copy."""
    tail_keep = MAX_BYTES - HEAD_KEEP - len(OMITTED_MIDDLE)
    if tail_keep < 1024:
        tail_keep = MAX_BYTES // 2
    head_len = MAX_BYTES - tail_keep - len(OMITTED_MIDDLE)
    head = text[:head_len]
    tail = text[-tail_keep:]
    head_cut = head.rfind("\n")
    if head_cut >= 0:
        head = head[: head_cut + 1]
    tail_cut = tail.find("\n")
    if tail_cut >= 0:
        tail_start = len(text) - tail_keep + tail_cut + 1
        tail = tail[tail_cut + 1 :]
    else:
        tail_start = len(text) - tail_keep
    before = text.count("\n", 0, tail_start)
    marker = OMITTED_MIDDLE.decode("ascii")
    window = head + marker + tail
    if len(window) > MAX_BYTES:
        window = window[:MAX_BYTES]
    return LogSpan(window, True, _tail_window_line(head), before + 1)


def prepare_span(text: str) -> LogSpan:
    """Window an in-memory log and remember how tail lines map back."""
    if len(text) <= MAX_BYTES and text.isascii():
        return LogSpan(text, False, None, None)
    if text.isascii():
        return _window_ascii(text)
    raw = text.encode("utf-8", errors="replace")
    window, truncated, tail_log_line = _window_bytes(raw)
    if not truncated:
        return LogSpan(text, False, None, None)
    return _span_from_window(window, True, tail_log_line)


def _read_capped(stream: io.BufferedIOBase, limit: int) -> tuple[bytes, bool]:
    """Read at most `limit` bytes. One extra byte records that more existed."""
    chunks: list[bytes] = []
    remaining = limit
    while remaining > 0:
        block = stream.read(min(65536, remaining))
        if not block:
            return b"".join(chunks), False
        chunks.append(block)
        remaining -= len(block)
    extra = stream.read(1)
    return b"".join(chunks), bool(extra)


def _read_window(stream: io.BufferedIOBase) -> tuple[bytes, bool, int | None]:
    """Read a stream, keeping only the head and the tail."""
    head = bytearray()
    total_newlines = 0
    while len(head) < HEAD_KEEP:
        block = stream.read(min(65536, HEAD_KEEP - len(head)))
        if not block:
            return bytes(head), False, None
        total_newlines += block.count(b"\n")
        head.extend(block)
    tail_keep = MAX_BYTES - HEAD_KEEP - len(OMITTED_MIDDLE)
    if tail_keep < 1024:
        tail_keep = MAX_BYTES // 2
    tail = bytearray()
    truncated = False
    while True:
        block = stream.read(65536)
        if not block:
            break
        truncated = True
        total_newlines += block.count(b"\n")
        tail.extend(block)
        if len(tail) > tail_keep:
            del tail[: len(tail) - tail_keep]
    if not truncated:
        return bytes(head), False, None
    window, tail_log_line = _finish_window(bytes(head), bytes(tail), total_newlines)
    return window, True, tail_log_line


def read_log_span(path: Path) -> LogSpan:
    """Read a log, keeping at most MAX_BYTES, and map tail lines back."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size <= MAX_BYTES:
            raw = handle.read()
            return LogSpan(raw.decode("utf-8", errors="replace"), False, None, None)
        head = handle.read(HEAD_KEEP)
        tail_keep = MAX_BYTES - HEAD_KEEP - len(OMITTED_MIDDLE)
        if tail_keep < 1024:
            tail_keep = MAX_BYTES // 2
        handle.seek(max(0, size - tail_keep))
        tail = handle.read(tail_keep)
        middle_start = len(head)
        middle_end = max(middle_start, size - tail_keep)
        handle.seek(middle_start)
        middle_newlines = 0
        remaining = middle_end - middle_start
        while remaining > 0:
            block = handle.read(min(65536, remaining))
            if not block:
                break
            middle_newlines += block.count(b"\n")
            remaining -= len(block)
    total_newlines = head.count(b"\n") + middle_newlines + tail.count(b"\n")
    window, tail_log_line = _finish_window(head, tail, total_newlines)
    return _span_from_window(window, True, tail_log_line)


def read_log_text(path: Path) -> tuple[str, bool]:
    """Read a log, keeping at most MAX_BYTES."""
    span = read_log_span(path)
    return span.text, span.truncated
