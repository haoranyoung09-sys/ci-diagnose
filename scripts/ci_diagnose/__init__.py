"""Core package for ci-diagnose (ci-fail-classify / ci-doctor).

Stdlib-only offline classifier for GitHub Actions failure logs.
"""

from __future__ import annotations

from pathlib import Path

VERSION = "0.21.0"
CATEGORIES = (
    "flake",
    "env",
    "test",
    "deps",
    "permissions",
    "infra",
    "unknown",
)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURES = REPO_ROOT / "fixtures" / "gha"
