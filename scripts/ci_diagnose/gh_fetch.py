"""Live GitHub Actions log retrieval via `gh run view --log-failed`."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass

from . import VERSION
from .redaction import redact
from .windowing import _read_capped, _read_window, _span_from_window

_STDERR_CAP = 256_000
# github.com/OWNER/REPO/actions/runs/RUN_ID, with an optional browser /job/N suffix.
_RUN_URL = re.compile(
    r"^https?://github\.com/"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+)"
    r"/actions/runs/(?P<run_id>\d+)"
    r"(?:/(?:job|jobs)/\d+)?"
    r"/?(?:\?.*)?$",
    re.IGNORECASE,
)
_REPO_SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
GH_TIMEOUT_SECONDS = 120


class GhError(Exception):
    """A live GitHub fetch cannot continue. The message is safe to print."""


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    truncated: bool = False
    tail_window_line: int | None = None
    tail_log_line: int | None = None


@dataclass(frozen=True)
class FetchedLog:
    text: str
    truncated: bool
    tail_window_line: int | None = None
    tail_log_line: int | None = None


@dataclass(frozen=True)
class RunRequest:
    repo: str
    run_id: str

    def command(self) -> list[str]:
        return [
            "gh",
            "run",
            "view",
            self.run_id,
            "--repo",
            self.repo,
            "--log-failed",
        ]


def parse_run_request(
    run_url: str | None,
    run_id: str | None,
    repo: str | None,
) -> RunRequest:
    """Resolve a public Actions run from a URL, a run id, or both plus --repo."""
    if run_url and run_id:
        raise GhError("Pass only one of --run-url or --run-id.")
    if not run_url and not run_id:
        raise GhError("Pass --run-url or --run-id.")

    parsed_repo: str | None = None
    parsed_id: str | None = None
    if run_url:
        match = _RUN_URL.match(run_url.strip())
        if match is None:
            raise GhError(
                "Could not read a GitHub Actions run URL. "
                "Expected https://github.com/OWNER/REPO/actions/runs/RUN_ID"
            )
        parsed_repo = f"{match.group('owner')}/{match.group('repo')}"
        parsed_id = match.group("run_id")
    if run_id:
        if not re.fullmatch(r"\d+", run_id):
            raise GhError("--run-id must be the numeric Actions run id.")
        parsed_id = run_id
    if repo:
        if _REPO_SLUG.fullmatch(repo) is None:
            raise GhError("--repo must look like owner/repo.")
        if parsed_repo and parsed_repo.lower() != repo.lower():
            raise GhError(
                f"--repo {repo} does not match the URL repository {parsed_repo}."
            )
        parsed_repo = repo
    if not parsed_repo or not parsed_id:
        raise GhError("--run-id needs --repo owner/repo.")
    return RunRequest(parsed_repo, parsed_id)


def format_dry_run(request: RunRequest) -> str:
    command = " ".join(request.command())
    return (
        f"ci-doctor {VERSION}\n"
        "dry_run: true\n"
        f"repo: {request.repo}\n"
        f"run_id: {request.run_id}\n"
        f"command: {command}\n"
    )


def dry_run_payload(request: RunRequest) -> dict[str, object]:
    return {
        "tool": "ci-doctor",
        "version": VERSION,
        "dry_run": True,
        "repo": request.repo,
        "run_id": request.run_id,
        "command": request.command(),
    }


def default_runner(argv: list[str]) -> CommandResult:
    """Run a command and keep the head and tail of stdout, at most MAX_BYTES."""
    try:
        proc = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError:
        raise GhError(
            "gh is not installed. Install the GitHub CLI, or save the failed log and run:\n"
            "  python3 scripts/diagnose.py <saved-log>"
        ) from None

    assert proc.stdout is not None
    assert proc.stderr is not None
    stdout_text = ""
    stderr_raw = b""
    truncated = False
    tail_window_line: int | None = None
    tail_log_line: int | None = None

    def consume_stdout() -> None:
        nonlocal stdout_text, truncated, tail_window_line, tail_log_line
        data, hit_cap, tail_line = _read_window(proc.stdout)
        truncated = hit_cap
        tail_log_line = tail_line
        if hit_cap and tail_line is not None:
            span = _span_from_window(data, True, tail_line)
            stdout_text = span.text
            tail_window_line = span.tail_window_line
        else:
            stdout_text = data.decode("utf-8", errors="replace")

    def consume_stderr() -> None:
        nonlocal stderr_raw
        data, hit_cap = _read_capped(proc.stderr, _STDERR_CAP)
        stderr_raw = data
        if hit_cap:
            proc.kill()

    out_thread = threading.Thread(target=consume_stdout, daemon=True)
    err_thread = threading.Thread(target=consume_stderr, daemon=True)
    out_thread.start()
    err_thread.start()
    try:
        try:
            returncode = proc.wait(timeout=GH_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            out_thread.join(timeout=5)
            err_thread.join(timeout=5)
            raise GhError(
                "gh timed out after 120s. Save the failed log and pass that file instead:\n"
                "  python3 scripts/diagnose.py <saved-log>"
            ) from None
        out_thread.join(timeout=5)
        err_thread.join(timeout=5)
        return CommandResult(
            returncode,
            stdout_text,
            stderr_raw.decode("utf-8", errors="replace"),
            truncated,
            tail_window_line,
            tail_log_line,
        )
    finally:
        proc.stdout.close()
        proc.stderr.close()


def ensure_gh_ready(
    runner: Callable[[list[str]], CommandResult],
    which: Callable[[str], str | None],
) -> None:
    """Fail closed before any log fetch. `which` and `runner` are injectable."""
    if not which("gh"):
        raise GhError(
            "gh is not installed. Install the GitHub CLI, or save the failed log and run:\n"
            "  python3 scripts/diagnose.py <saved-log>"
        )
    status = runner(["gh", "auth", "status"])
    if status.returncode != 0:
        raise GhError(
            "gh is not logged in. Run `gh auth login` in your own terminal, "
            "or save the failed log and run:\n"
            "  python3 scripts/diagnose.py <saved-log>"
        )


def fetch_failed_log(
    request: RunRequest,
    *,
    runner: Callable[[list[str]], CommandResult] = default_runner,
    which: Callable[[str], str | None] = shutil.which,
) -> FetchedLog:
    """Fetch failed-step logs and redact them before the caller scores them."""
    ensure_gh_ready(runner, which)
    result = runner(request.command())
    if result.returncode != 0 and not (result.truncated and result.stdout.strip()):
        detail = redact((result.stderr or result.stdout or "").strip())
        detail = detail[:400]
        message = f"gh could not fetch the failed log (exit {result.returncode})."
        if detail:
            message = f"{message}\n{detail}"
        raise GhError(message)
    if not result.stdout.strip():
        raise GhError(
            "gh returned an empty failed-step log. The run may still be in "
            "progress, or no step failed."
        )
    return FetchedLog(
        redact(result.stdout),
        result.truncated,
        result.tail_window_line,
        result.tail_log_line,
    )
