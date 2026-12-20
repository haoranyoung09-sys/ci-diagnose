"""Fixture corpus loading, schema validation, and path helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import CATEGORIES, REPO_ROOT
from .redaction import _FORBIDDEN_IN_CORPUS
from .windowing import MAX_BYTES

SYNTHETIC_MARKERS = (
    "synthetic redacted fixture",
    "not a real workflow run",
)
HOST_BY_DIR = {"gha": "github-actions"}
ALLOWED_SOURCES = {"synthetic", "redacted-public"}


class CorpusError(Exception):
    """A fixture on disk is missing, unsafe, or internally inconsistent."""


def _scan_forbidden(label: str, text: str) -> None:
    for pattern in _FORBIDDEN_IN_CORPUS:
        match = pattern.search(text)
        if match:
            raise CorpusError(
                f"{label} contains a forbidden secret-like pattern "
                f"({pattern.pattern}); fixtures must stay redacted"
            )


def _require_str(meta: dict[str, object], key: str, where: str) -> str:
    value = meta.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CorpusError(f"{where}: {key} must be a non-empty string")
    return value


def load_fixture(directory: Path) -> dict[str, object]:
    meta_path = directory / "meta.json"
    log_path = directory / "log.txt"
    where = directory.name
    if not meta_path.is_file() or not log_path.is_file():
        raise CorpusError(f"{where}: needs meta.json and log.txt")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CorpusError(f"{where}: meta.json is not valid JSON ({exc})") from exc
    if not isinstance(meta, dict):
        raise CorpusError(f"{where}: meta.json must be an object")

    fixture_id = _require_str(meta, "id", where)
    label = _require_str(meta, "label", where)
    notes = _require_str(meta, "notes", where)
    source = _require_str(meta, "source", where)
    if fixture_id != directory.name:
        raise CorpusError(f"{where}: id {fixture_id!r} does not match the directory")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fixture_id):
        raise CorpusError(f"{where}: id must be lowercase kebab-case")
    if label not in CATEGORIES:
        raise CorpusError(f"{where}: label {label!r} is not in the v0 taxonomy")
    if len(notes) < 20:
        raise CorpusError(f"{where}: notes must describe the case (20+ characters)")
    if source not in ALLOWED_SOURCES:
        raise CorpusError(
            f"{where}: source must be one of {', '.join(sorted(ALLOWED_SOURCES))}"
        )
    if meta.get("redacted") is not True:
        raise CorpusError(f"{where}: redacted must be true")

    expected_host = HOST_BY_DIR.get(directory.parent.name)
    host = meta.get("host")
    if expected_host:
        if host != expected_host:
            raise CorpusError(f"{where}: host must be {expected_host!r}")
    elif host is not None and not isinstance(host, str):
        raise CorpusError(f"{where}: host must be a string when set")

    if log_path.stat().st_size > MAX_BYTES:
        raise CorpusError(
            f"{where}: log.txt is larger than {MAX_BYTES} bytes; fixtures must stay small"
        )
    log_text = log_path.read_text(encoding="utf-8")
    if not log_text.strip():
        raise CorpusError(f"{where}: log.txt is empty")
    if source == "synthetic":
        missing = [marker for marker in SYNTHETIC_MARKERS if marker not in log_text]
        if missing:
            raise CorpusError(
                f"{where}: synthetic log must include {missing} "
                "so the corpus stays obviously invented"
            )
    else:
        lowered = log_text.lower()
        if "redacted" not in lowered:
            raise CorpusError(f"{where}: redacted-public logs must say they are redacted")

    blob = meta_path.read_text(encoding="utf-8") + "\n" + log_text
    _scan_forbidden(where, blob)
    return {
        "id": fixture_id,
        "directory": directory,
        "log_path": log_path,
        "log_text": log_text,
        "meta": meta,
    }


def load_fixtures(directory: Path) -> list[dict[str, object]]:
    if not directory.is_dir():
        raise CorpusError(f"fixtures directory not found: {directory}")
    children = sorted(path for path in directory.iterdir() if path.is_dir())
    if not children:
        raise CorpusError(f"no fixture directories in {directory}")
    fixtures: list[dict[str, object]] = []
    errors: list[str] = []
    for child in children:
        try:
            fixtures.append(load_fixture(child))
        except CorpusError as exc:
            errors.append(str(exc))
    if errors:
        raise CorpusError("\n".join(errors))
    return fixtures


def display_path(path: Path) -> str:
    resolved = path.resolve()
    for base in (REPO_ROOT.resolve(), Path.cwd().resolve()):
        try:
            return resolved.relative_to(base).as_posix()
        except ValueError:
            continue
    return path.as_posix()


def resolve_dir(path: Path) -> Path:
    if path.is_dir():
        return path
    alternative = (REPO_ROOT / path).resolve()
    if alternative.is_dir():
        return alternative
    return path


def resolve_file(path: Path) -> Path:
    if path.is_file():
        return path
    alternative = REPO_ROOT / path
    if alternative.is_file():
        return alternative
    return path
