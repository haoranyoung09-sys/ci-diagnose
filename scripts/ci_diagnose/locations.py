"""Compiler source-location extraction, separate from log line numbers."""

from __future__ import annotations

import re

from .redaction import _line_may_hold_secret, normalize_line, redact
from .windowing import LogSpan

_SOURCE_EXTS = (
    "py",
    "pyi",
    "java",
    "kt",
    "kts",
    "cs",
    "go",
    "rs",
    "ts",
    "tsx",
    "js",
    "jsx",
    "c",
    "cc",
    "cpp",
    "cxx",
    "h",
    "hh",
    "hpp",
    "swift",
)
_SOURCE_FILE = re.compile(
    r"(?<![A-Za-z0-9_/.\\-])(?P<path>(?:[A-Za-z]:)?[^\s\"'():<>|]+?\.(?:"
    + "|".join(_SOURCE_EXTS)
    + r")):(?P<line>\d+)(?::(?P<col>\d+))?(?::|\s|\)|$)"
)
_SOURCE_PARENS = re.compile(
    r"(?<![A-Za-z0-9_/.\\-])(?P<path>(?:[A-Za-z]:\\[^\s\"'():<>|]+|[^\s\"'():<>|]+?\.(?:"
    + "|".join(_SOURCE_EXTS)
    + r")))\((?P<line>\d+)(?:,(?P<col>\d+))?\)\s*:"
)
_SOURCE_PYTHON = re.compile(
    r'File "(?P<path>[^"\r\n]{1,240})", line (?P<line>\d+)\b'
)
_SOURCE_RUST = re.compile(
    r"-->\s+(?P<path>\S+?):(?P<line>\d+):(?P<col>\d+)"
)
_SOURCE_FILE_URL = re.compile(
    r"file://(?P<path>/[^\s:]+\.(?:kt|kts|swift|java|py|go|rs|ts|cs)):(?P<line>\d+):(?P<col>\d+)"
)


def _clean_source_path(path: str) -> str | None:
    """Return a source path, or None when it looks like a URL or a secret."""
    cleaned = path.strip().strip('"').strip("'")
    if cleaned.startswith("file://"):
        cleaned = cleaned[len("file://") :]
    lowered = cleaned.lower()
    if (
        "://" in lowered
        or lowered.startswith("http")
        or cleaned.startswith("//")
        or cleaned.startswith(":")
        or any(ch in cleaned for ch in (" ", "\t", "(", ")"))
    ):
        return None
    if any(
        token in cleaned
        for token in ("ghp_", "github_pat_", "AKIA", "eyJ", "[REDACTED")
    ):
        return None
    if not any(sep in cleaned for sep in ("/", "\\", ".")):
        return None
    if len(cleaned) > 240:
        return None
    return cleaned


def _source_hit(
    path: str, line_text: str, column_text: str | None
) -> dict[str, object] | None:
    cleaned = _clean_source_path(path)
    if cleaned is None:
        return None
    try:
        line_no = int(line_text)
    except ValueError:
        return None
    if line_no < 1 or line_no > 1_000_000:
        return None
    column = None
    if column_text:
        try:
            column = int(column_text)
        except ValueError:
            column = None
        if column is not None and (column < 1 or column > 100_000):
            column = None
    return {"path": cleaned, "line": line_no, "column": column}


def _locations_on_line(line: str) -> list[dict[str, object]]:
    """Source positions written by a compiler. Not log line numbers."""
    found: list[dict[str, object]] = []
    seen: set[tuple[str, int, int | None]] = set()

    def add(hit: dict[str, object] | None) -> None:
        if hit is None:
            return
        key = (
            str(hit["path"]),
            int(hit["line"]),
            hit["column"] if isinstance(hit["column"], int) else None,
        )
        if key in seen:
            return
        seen.add(key)
        found.append(hit)

    for match in _SOURCE_PYTHON.finditer(line):
        add(_source_hit(match.group("path"), match.group("line"), None))
    for match in _SOURCE_PARENS.finditer(line):
        add(_source_hit(match.group("path"), match.group("line"), match.group("col")))
    for match in _SOURCE_RUST.finditer(line):
        add(_source_hit(match.group("path"), match.group("line"), match.group("col")))
    for match in _SOURCE_FILE.finditer(line):
        add(_source_hit(match.group("path"), match.group("line"), match.group("col")))
    for match in _SOURCE_FILE_URL.finditer(line):
        add(_source_hit(match.group("path"), match.group("line"), match.group("col")))
    return found


def _collect_locations(
    lines: list[str], evidence_lines: list[int], span: LogSpan
) -> list[dict[str, object]]:
    """Look beside evidence lines so a rustc ``-->`` line is not missed."""
    found: list[dict[str, object]] = []
    seen: set[tuple[str, int, int | None]] = set()
    for evidence_line in evidence_lines:
        start = max(1, evidence_line - 8)
        end = min(len(lines), evidence_line + 8)
        for window_line in range(start, end + 1):
            raw = lines[window_line - 1]
            if "ci-doctor omitted middle of log" in raw:
                continue
            cleaned = normalize_line(raw)
            redacted = redact(cleaned) if _line_may_hold_secret(cleaned) else cleaned
            for hit in _locations_on_line(redacted):
                column = hit["column"] if isinstance(hit["column"], int) else None
                key = (str(hit["path"]), int(hit["line"]), column)
                if key in seen:
                    continue
                seen.add(key)
                found.append(
                    {
                        "path": hit["path"],
                        "line": hit["line"],
                        "column": column,
                        "window_line": window_line,
                        "log_line": span.log_line(window_line, redacted),
                    }
                )
            if len(found) >= 3:
                return found
    return found


def _location_step(locations: list[dict[str, object]], category: str) -> str:
    first = locations[0]
    place = f"{first['path']}:{first['line']}"
    if isinstance(first.get("column"), int):
        place += f":{first['column']}"
    window_line = first.get("window_line")
    log_line = first.get("log_line")
    where = f"window line {window_line}"
    if isinstance(log_line, int) and log_line != window_line:
        where += f", original log line {log_line}"
    extra = ""
    if len(locations) > 1:
        extra = f" {len(locations)} source locations were found; this is the first."
    if category == "env":
        action = "The message names a missing tool or pack, not a logic change."
    elif category == "test":
        action = "Change that source line or the test that points at it. Do not delete the file to force a green build."
    else:
        action = "Quote that source line. Do not invent a different file."
    return (
        f"Open {place}. That is a source location, not a log position ({where})."
        f"{extra} {action}"
    )
