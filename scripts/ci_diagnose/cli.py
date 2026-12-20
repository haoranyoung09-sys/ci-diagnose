"""Command-line interface for ci-diagnose."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import DEFAULT_FIXTURES, VERSION
from .corpus import (
    CorpusError,
    load_fixture,
    load_fixtures,
    resolve_dir,
    resolve_file,
)
from .gh_fetch import (
    GhError,
    dry_run_payload,
    fetch_failed_log,
    format_dry_run,
    parse_run_request,
)
from .report import build_report, diagnose_fixture, format_batch, format_report
from .self_check import run_self_check
from .windowing import LogSpan, read_log_span


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="diagnose.py",
        allow_abbrev=False,
        description=(
            "Classify a CI log into the ci-doctor v0 taxonomy and print a "
            "redacted report. Offline logs and fixtures, or a live Actions run via gh."
        ),
    )
    parser.add_argument("log", nargs="?", help="Path to a CI log")
    parser.add_argument("--fixture", help="Fixture id under the fixtures directory")
    parser.add_argument(
        "--fixtures-dir",
        help="Classify every fixture directory (each needs meta.json and log.txt)",
    )
    parser.add_argument(
        "--run-url",
        help="GitHub Actions run URL (https://github.com/OWNER/REPO/actions/runs/ID)",
    )
    parser.add_argument("--run-id", help="Numeric Actions run id; requires --repo")
    parser.add_argument(
        "--repo",
        help="owner/repo for --run-id, or a check against --run-url",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --run-url or --run-id, print the gh command and do not fetch",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format (default: text)",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Run redaction and taxonomy self-checks",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ci-doctor {VERSION}",
    )
    args = parser.parse_args(argv)

    modes = [
        bool(args.log),
        bool(args.fixture),
        bool(args.fixtures_dir),
        bool(args.run_url) or bool(args.run_id),
    ]
    if sum(modes) > 1:
        parser.error("pass only one log source: a path, --fixture, --fixtures-dir, or a run")
    if args.dry_run and not (args.run_url or args.run_id):
        parser.error("--dry-run is only for --run-url or --run-id")
    if args.repo and not (args.run_url or args.run_id):
        parser.error("--repo is only for --run-url or --run-id")
    if not any(modes) and not args.self_check:
        parser.print_help(sys.stderr)
        return 2

    as_json = args.format == "json"
    if args.self_check:
        check_code = run_self_check(main)
        if check_code != 0:
            return check_code
        if not any(modes):
            return 0

    try:
        if args.fixtures_dir:
            directory = resolve_dir(Path(args.fixtures_dir))
            fixtures = load_fixtures(directory)
            reports = [diagnose_fixture(fixture) for fixture in fixtures]
            failed = [
                (
                    f"{report['id']}: classified as {report['category']}, "
                    f"expected {report['expected_label']}"
                )
                for report in reports
                if report["label_match"] is False
            ]
            payload: dict[str, object] = {
                "tool": "ci-doctor",
                "version": VERSION,
                "count": len(reports),
                "matched": len(reports) - len(failed),
                "failed": failed,
                "reports": reports,
            }
            if as_json:
                print(json.dumps(payload, indent=2, ensure_ascii=False))
            else:
                print(format_batch(payload), end="")
            return 1 if failed else 0

        if args.fixture:
            directory = resolve_dir(DEFAULT_FIXTURES)
            candidate = directory / args.fixture
            if not candidate.is_dir():
                known_dirs = sorted(
                    path.name for path in directory.iterdir() if path.is_dir()
                ) if directory.is_dir() else []
                known = ", ".join(known_dirs)
                print(
                    f"unknown fixture {args.fixture!r}. "
                    f"Run --fixtures-dir to list ids. Known: {known}",
                    file=sys.stderr,
                )
                return 2
            report = diagnose_fixture(load_fixture(candidate))
        elif args.log:
            log_path = resolve_file(Path(args.log))
            if not log_path.is_file():
                print(
                    f"log not found: {args.log}. "
                    "Pass a saved log, --fixture, or --run-url.",
                    file=sys.stderr,
                )
                return 2
            span = read_log_span(log_path)
            report = build_report(
                span.text,
                log_path=log_path,
                truncated=span.truncated,
                span=span,
            )
        elif args.run_url or args.run_id:
            request = parse_run_request(args.run_url, args.run_id, args.repo)
            if args.dry_run:
                if as_json:
                    print(json.dumps(dry_run_payload(request), indent=2))
                else:
                    print(format_dry_run(request), end="")
                return 0
            fetched = fetch_failed_log(request)
            span = LogSpan(
                fetched.text,
                fetched.truncated,
                fetched.tail_window_line,
                fetched.tail_log_line,
            )
            report = build_report(fetched.text, truncated=fetched.truncated, span=span)
            report["id"] = f"{request.repo}#{request.run_id}"
            report["log"] = " ".join(request.command())
            report["repo"] = request.repo
            report["run_id"] = request.run_id
            report["source"] = "github-actions"
            report["synthetic"] = False
            report["host"] = "github-actions"
        else:
            parser.print_help(sys.stderr)
            return 2

        if as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(format_report(report), end="")
        if report.get("label_match") is False:
            return 1
        return 0
    except (CorpusError, GhError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
