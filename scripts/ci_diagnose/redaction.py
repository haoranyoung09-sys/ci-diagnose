"""Line normalization and best-effort secret redaction."""

from __future__ import annotations

import re

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
# gh run view --log-failed lines look like:
#   <job>\t<step>\t2026-10-26T01:14:22.1038427Z message
# Require the timestamp so a tab-separated test line (Go's FAIL\tpackage\t0.02s)
# is not treated as a job/step prefix.
_GH_PREFIX = re.compile(
    r"^(?:[^\t\n]+\t[^\t\n]+\t)?"
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s+"
)

_PRIVATE_KEY_BEGIN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE
)
_PRIVATE_KEY_END = re.compile(
    r"-----END [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE
)

_SECRET_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.IGNORECASE,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*", re.IGNORECASE),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"-----END [A-Z0-9 ]*PRIVATE KEY-----.*", re.IGNORECASE),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{8,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (re.compile(r"\bglpat-[A-Za-z0-9_\-]{8,}\b"), "[REDACTED_GITLAB_TOKEN]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_SLACK_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_ACCESS_KEY]"),
    (
        re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_\-]{10,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
        ),
        "[REDACTED_JWT]",
    ),
    (
        re.compile(r"(?i)(https?://[^/\s:]+:)[^@\s/]+@"),
        r"\1[REDACTED]@",
    ),
    (
        re.compile(r"(?i)(authorization\s*:\s*bearer\s+)\S+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)(authorization\s*:\s*basic\s+)\S+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\bASIA[0-9A-Z]{16}\b"),
        "[REDACTED_AWS_ACCESS_KEY]",
    ),
    (
        re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),
        "[REDACTED_NPM_TOKEN]",
    ),
    (
        re.compile(r"\bpypi-[A-Za-z0-9_\-]{16,}\b"),
        "[REDACTED_PYPI_TOKEN]",
    ),
    (
        re.compile(r"\bdckr_pat_[A-Za-z0-9_\-]{16,}\b"),
        "[REDACTED_DOCKER_TOKEN]",
    ),
    (
        re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
        "[REDACTED_HF_TOKEN]",
    ),
    (
        re.compile(
            r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+"
        ),
        "[REDACTED_SLACK_WEBHOOK]",
    ),
    (
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(bearer\s+)(?!\[REDACTED\])"
            r"[A-Za-z0-9\-._~+/]{20,}"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)([\"'](?:aws_secret_access_key|aws_session_token|npm_token|"
            r"auth_token|_?authtoken|api[_-]?key|refresh_token|client_secret|"
            r"secret_key|token|password|passwd|secret)[\"']\s*[:=]\s*[\"'])"
            r"(?!\[REDACTED\])(?!(?:read|write|none)[\"'])[^\"'\r\n]+([\"'])"
        ),
        r"\1[REDACTED]\2",
    ),
    (
        re.compile(
            r"(?i)\b((?:aws_secret_access_key|aws_session_token|npm_token|"
            r"auth_token|_?authtoken|api[_-]?key|refresh_token|client_secret|"
            r"secret_key|token|password|passwd|secret)"
            r"\s*[=:]\s*)(?!\[REDACTED\])(?!(?:read|write|none)\b)\S+"
        ),
        r"\1[REDACTED]",
    ),
)

_SECRET_GATE = re.compile(
    r"(?:=|://|eyJ|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|"
    r"AKIA|ASIA|AIza|sk-|sk_|npm_|pypi-|dckr_pat_|hf_|"
    r"hooks\.slack\.com|private key|bearer\b|authorization\b|"
    r"(?:token|password|passwd|secret|api[_-]?key)\s*[\"']?\s*:)",
    re.IGNORECASE,
)

_FORBIDDEN_IN_CORPUS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{8,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{8,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:password|aws_secret_access_key|aws_session_token|"
        r"api[_-]?key|client_secret|refresh_token|secret_key)\s*=\s*\S+"
    ),
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36}\b"),
    re.compile(r"\bdckr_pat_[A-Za-z0-9_\-]{16,}\b"),
    re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
    ),
)


def _line_may_hold_secret(line: str) -> bool:
    """Cheap gate aligned with _SECRET_RULES so plain lines skip 20+ regexes."""
    return _SECRET_GATE.search(line) is not None


def redact(text: str) -> str:
    """Best-effort secret redaction. Not a complete secret scanner."""
    for pattern, repl in _SECRET_RULES:
        text = pattern.sub(repl, text)
    return text


def normalize_line(line: str) -> str:
    line = _ANSI.sub("", line.rstrip("\n\r"))
    if "\r" in line:
        line = line.replace("\r", " ")
    return _GH_PREFIX.sub("", line).rstrip()
