#!/usr/bin/env python3
"""CI failure triage for the ci-doctor corpus and for live GitHub Actions runs.

Thin CLI entrypoint and backwards-compatible facade over ``scripts/ci_diagnose``.
Stdlib only. Evidence is redacted before it is scored and printed.

Exit codes:
  0  report produced; every fixture label matched when a corpus was checked
  1  self-check failed, or a fixture label did not match
  2  usage error, missing path, invalid fixture metadata, or gh unavailable
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from ci_diagnose import (  # noqa: E402
    CATEGORIES,
    DEFAULT_FIXTURES,
    REPO_ROOT,
    VERSION,
)
from ci_diagnose import rules as _rules_mod  # noqa: E402
from ci_diagnose.classifier import (  # noqa: E402
    EVIDENCE_POOL,
    MAX_EVIDENCE,
    MIN_SCORE,
    Classification,
    Hit,
    classify,
    confidence_level,
)
from ci_diagnose.cli import main  # noqa: E402
from ci_diagnose.corpus import (  # noqa: E402
    ALLOWED_SOURCES,
    HOST_BY_DIR,
    SYNTHETIC_MARKERS,
    CorpusError,
    display_path,
    load_fixture,
    load_fixtures,
    resolve_dir,
    resolve_file,
)
from ci_diagnose.gh_fetch import (  # noqa: E402
    GH_TIMEOUT_SECONDS,
    CommandResult,
    FetchedLog,
    GhError,
    RunRequest,
    default_runner,
    dry_run_payload,
    ensure_gh_ready,
    fetch_failed_log,
    format_dry_run,
    parse_run_request,
)
from ci_diagnose.locations import (  # noqa: E402
    _clean_source_path,
    _collect_locations,
    _location_step,
    _locations_on_line,
)
from ci_diagnose.redaction import (  # noqa: E402
    _FORBIDDEN_IN_CORPUS,
    _SECRET_GATE,
    _SECRET_RULES,
    _line_may_hold_secret,
    normalize_line,
    redact,
)
from ci_diagnose.report import (  # noqa: E402
    build_report,
    diagnose_fixture,
    format_batch,
    format_report,
)
from ci_diagnose.rules import (  # noqa: E402
    COMPILED,
    FAST_NEEDLES,
    NEEDLE_RULES,
    NEEDLES,
    NEXT_STEPS,
    RULES,
    UNFILTERED,
    Rule,
    _parse_regex_tree,
    _regex_internals,
    _required_needles,
)
from ci_diagnose.self_check import run_self_check as _run_self_check  # noqa: E402
from ci_diagnose.windowing import (  # noqa: E402
    HEAD_KEEP,
    MAX_BYTES,
    OMITTED_MIDDLE,
    LogSpan,
    _span_from_window,
    _window_bytes,
    prepare_span,
    read_log_span,
    read_log_text,
)


def run_self_check() -> int:
    return _run_self_check(main)


__all__ = [
    "ALLOWED_SOURCES",
    "CATEGORIES",
    "COMPILED",
    "CommandResult",
    "CorpusError",
    "DEFAULT_FIXTURES",
    "EVIDENCE_POOL",
    "FAST_NEEDLES",
    "FetchedLog",
    "GH_TIMEOUT_SECONDS",
    "GhError",
    "HEAD_KEEP",
    "HOST_BY_DIR",
    "Hit",
    "LogSpan",
    "MAX_BYTES",
    "MAX_EVIDENCE",
    "MIN_SCORE",
    "NEEDLES",
    "NEEDLE_RULES",
    "NEXT_STEPS",
    "OMITTED_MIDDLE",
    "REPO_ROOT",
    "RULES",
    "Rule",
    "RunRequest",
    "SYNTHETIC_MARKERS",
    "UNFILTERED",
    "VERSION",
    "Classification",
    "_FORBIDDEN_IN_CORPUS",
    "_SECRET_GATE",
    "_SECRET_RULES",
    "_clean_source_path",
    "_collect_locations",
    "_line_may_hold_secret",
    "_location_step",
    "_locations_on_line",
    "_parse_regex_tree",
    "_regex_internals",
    "_required_needles",
    "_rules_mod",
    "_span_from_window",
    "_window_bytes",
    "build_report",
    "classify",
    "confidence_level",
    "default_runner",
    "diagnose_fixture",
    "display_path",
    "dry_run_payload",
    "ensure_gh_ready",
    "fetch_failed_log",
    "format_batch",
    "format_dry_run",
    "format_report",
    "load_fixture",
    "load_fixtures",
    "main",
    "normalize_line",
    "parse_run_request",
    "prepare_span",
    "read_log_span",
    "read_log_text",
    "redact",
    "resolve_dir",
    "resolve_file",
    "run_self_check",
]


if __name__ == "__main__":
    sys.exit(main())
