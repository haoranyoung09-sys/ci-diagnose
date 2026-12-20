"""Built-in offline self-checks for redaction, taxonomy, and gh parsing."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout

from . import CATEGORIES
from .classifier import MIN_SCORE, classify
from .gh_fetch import (
    CommandResult,
    GhError,
    ensure_gh_ready,
    fetch_failed_log,
    parse_run_request,
)
from .redaction import redact
from .report import build_report
from .rules import NEXT_STEPS, RULES


def run_self_check(run_cli: Callable[[list[str]], int]) -> int:
    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    token = "ghp_" + ("a" * 36)
    aws = "AKIA" + ("0" * 16)
    secret = "example-value-not-real"
    raw = (
        f"Authorization: Bearer {token}\n"
        f"key={aws}\n"
        f"password={secret}\n"
        f"https://npm:{secret}@registry.example.com/npm\n"
        "NODE_AUTH_TOKEN is empty\n"
        "DATABASE_URL is not set\n"
    )
    cleaned = redact(raw)
    check(token not in cleaned, "github token leaked")
    check(aws not in cleaned, "aws key leaked")
    check(secret not in cleaned, "password leaked")
    check("NODE_AUTH_TOKEN is empty" in cleaned, "env name was redacted")
    check("DATABASE_URL is not set" in cleaned, "DATABASE_URL name was redacted")
    supplied = redact("Input required and not supplied: NODE_AUTH_TOKEN")
    check(
        supplied == "Input required and not supplied: NODE_AUTH_TOKEN",
        "input name was redacted",
    )
    scope = "The job was not granted id-token: write."
    check(redact(scope) == scope, "permission scope was redacted")
    check(redact(cleaned) == cleaned, "redact is not idempotent")
    jwt = (
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
        ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
        ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    )
    check(jwt not in redact("bearer " + jwt), "jwt leaked")
    asia = "ASIA" + ("0" * 16)
    stripe = "sk_live_" + ("a" * 24)
    npm_token = "npm_" + ("b" * 36)
    slack = (
        "https://hooks.slack.com/services/"
        + "T" + ("0" * 8)
        + "/B" + ("0" * 8)
        + "/" + ("X" * 24)
    )
    client_secret = "client_secret=example-client-secret-value"
    extra = redact(
        f"{asia}\n{stripe}\n{npm_token}\n{slack}\n{client_secret}\n"
        "x-api-key: example-header-secret\n"
    )
    check(asia not in extra, "aws session key leaked")
    check(stripe not in extra, "stripe key leaked")
    check(npm_token not in extra, "npm token leaked")
    check("hooks.slack.com" not in extra, "slack webhook leaked")
    check("example-client-secret-value" not in extra, "client secret leaked")
    check("example-header-secret" not in extra, "api key header leaked")
    check(redact(extra) == extra, "extended redact is not idempotent")
    check(redact(scope) == scope, "permission scope still intact")

    samples = {
        "test": "FAIL src/a.test.ts\nExpected: 1\nReceived: 2\nexpect(received).toBe(expected)\n",
        "env": "Error: Required environment variable DATABASE_URL is not set\n",
        "deps": "npm ERR! code ERESOLVE\nnpm ERR! ERESOLVE unable to resolve dependency tree\n",
        "permissions": "HttpError: Resource not accessible by integration\n",
        "flake": "Suspected flake: passed on the automatic rerun\nExceeded timeout of 5000 ms\n",
        "infra": "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory\n",
        "unknown": "##[error]Process completed with exit code 1.\n",
    }
    for expected, sample in samples.items():
        got = classify(sample)
        check(
            got.category == expected,
            f"sample {expected} classified as {got.category}",
        )
        if expected == "unknown":
            check(got.confidence_level == "low", "unknown sample should be low confidence")
        else:
            check(
                got.confidence >= 0.6,
                f"{expected} confidence too low ({got.confidence})",
            )

    prefixed = (
        "build\tRun tests\t2026-10-26T01:14:22.1038427Z FAIL src/a.test.ts\n"
        "build\tRun tests\t2026-10-26T01:14:22.1038427Z Expected: 1\n"
        "build\tRun tests\t2026-10-26T01:14:22.1038427Z Received: 2\n"
    )
    prefixed_result = classify(prefixed)
    check(prefixed_result.category == "test", "gh log prefix hid the Jest failure")
    check(prefixed_result.prefix_stripped, "gh log prefix was not stripped")

    mixed = (
        "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory\n"
        "FAIL src/a.test.ts\n"
    )
    check(classify(mixed).category == "infra", "heap OOM lost to a stray FAIL line")

    leaked = classify(
        "FAIL src/a.test.ts\nExpected: 1\nAuthorization: Bearer " + token + "\n"
    )
    blob = json.dumps(leaked.evidence)
    check(token not in blob, "evidence leaked a token")
    check(leaked.category == "test", "token line flipped the category")
    check(all(rule.category in CATEGORIES for rule in RULES), "rule outside taxonomy")
    check(set(NEXT_STEPS) == set(CATEGORIES), "next steps missing a category")

    go_line = "FAIL\texample.com/example-app/api\t0.021s\n--- FAIL: TestHealth (0.00s)\n"
    go_result = classify(go_line)
    check(go_result.category == "test", "go FAIL")
    check(not go_result.prefix_stripped, "go tabs were treated as a gh prefix")
    check(classify("ERR_PNPM_OUTDATED_LOCKFILE\n").category == "deps", "pnpm lockfile")
    check(
        classify(
            "Test timeout of 30000ms exceeded.\nSuspected flake: passed on the previous run\n"
        ).category
        == "flake",
        "playwright timeout",
    )
    hard_unknown = "##[error]The operation was canceled.\nNo step log was uploaded.\n"
    hard = classify(hard_unknown)
    check(hard.category == "unknown", f"hard unknown classified as {hard.category}")
    check(max(hard.scores.values()) < MIN_SCORE, "hard unknown cleared the threshold")

    sample_url = (
        "https://github.com/example-org/example-app/actions/runs/123456789/job/42"
    )
    request = parse_run_request(sample_url, None, None)
    check(request.repo == "example-org/example-app", "url repo")
    check(request.run_id == "123456789", "url run id")
    check("--job" not in request.command(), "browser job id leaked into gh argv")
    check(
        request.command()
        == [
            "gh",
            "run",
            "view",
            "123456789",
            "--repo",
            "example-org/example-app",
            "--log-failed",
        ],
        "gh argv",
    )
    try:
        parse_run_request(None, "55", None)
        check(False, "run id without repo should fail")
    except GhError as exc:
        check("--repo" in str(exc), "missing repo message")
    try:
        parse_run_request(sample_url, None, "other/repo")
        check(False, "mismatched repo should fail")
    except GhError as exc:
        check("does not match" in str(exc), "repo mismatch message")

    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        dry_code = run_cli(["--run-url", sample_url, "--dry-run", "--format", "text"])
    dry_text = out.getvalue()
    check(dry_code == 0, f"dry-run exit {dry_code}: {err.getvalue()}")
    check("dry_run: true" in dry_text, "dry-run marker")
    check(
        "gh run view 123456789 --repo example-org/example-app --log-failed" in dry_text,
        "dry-run command",
    )
    check("--job" not in dry_text, "dry-run included a job id")

    try:
        ensure_gh_ready(lambda _argv: CommandResult(0, "", ""), lambda _name: None)
        check(False, "missing gh should fail")
    except GhError as exc:
        check("not installed" in str(exc), "missing gh message")
        check("Traceback" not in str(exc), "missing gh traceback")

    calls: list[list[str]] = []

    def unauth(argv: list[str]) -> CommandResult:
        calls.append(argv)
        return CommandResult(1, "", "You are not logged into any GitHub hosts")

    try:
        fetch_failed_log(
            request,
            runner=unauth,
            which=lambda _name: "/usr/bin/gh",
        )
        check(False, "logged-out gh should fail")
    except GhError as exc:
        message = str(exc)
        check("not logged in" in message, "logged-out message")
        check("not logged into" not in message, "raw gh auth stderr leaked")
        check("Traceback" not in message, "logged-out traceback")
        check(calls == [["gh", "auth", "status"]], f"logged-out calls {calls}")

    def authed(argv: list[str]) -> CommandResult:
        if argv[:3] == ["gh", "auth", "status"]:
            return CommandResult(0, "", "")
        return CommandResult(
            0,
            "FAIL src/a.test.ts\nAuthorization: Bearer " + token + "\nExpected: 1\n",
            "",
        )

    fetched = fetch_failed_log(request, runner=authed, which=lambda _name: "/usr/bin/gh")
    check(token not in fetched.text, "fetched log was not redacted before scoring")
    check(fetched.truncated is False, "small fetch was marked truncated")
    fetched_report = build_report(fetched.text, truncated=fetched.truncated)
    check(fetched_report["category"] == "test", "redacted fetch lost the test signal")
    check(token not in json.dumps(fetched_report), "live report leaked a token")

    if failures:
        for item in failures:
            print(f"self-check: {item}", file=sys.stderr)
        return 1
    print("self-check: ok", file=sys.stderr)
    return 0
