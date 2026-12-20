"""Edge cases for scripts/diagnose.py. Stdlib unittest only."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("diagnose", ROOT / "scripts" / "diagnose.py")
assert SPEC is not None and SPEC.loader is not None
diagnose = importlib.util.module_from_spec(SPEC)
sys.modules["diagnose"] = diagnose
SPEC.loader.exec_module(diagnose)

TOKEN = "ghp_" + ("a" * 36)
JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
    ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
)
SYNTHETIC = "synthetic redacted fixture\nnot a real workflow run\n"


def run_main(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = diagnose.main(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return code, out.getvalue(), err.getvalue()


def write_fixture(root: Path, fixture_id: str, meta: dict[str, object], log: str) -> Path:
    directory = root / "gha" / fixture_id
    directory.mkdir(parents=True)
    (directory / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (directory / "log.txt").write_text(log, encoding="utf-8")
    return directory


def valid_meta(fixture_id: str, **overrides: object) -> dict[str, object]:
    meta: dict[str, object] = {
        "id": fixture_id,
        "label": "unknown",
        "notes": "Synthetic case used only by the edge-case tests.",
        "source": "synthetic",
        "redacted": True,
        "host": "github-actions",
    }
    meta.update(overrides)
    return meta


class EmptyLogsTest(unittest.TestCase):
    def test_empty_string_is_unknown(self) -> None:
        result = diagnose.classify("")
        self.assertEqual(result.category, "unknown")
        self.assertEqual(result.confidence_level, "low")
        self.assertEqual(result.confidence, 0.2)
        self.assertEqual(result.signals, ["no taxonomy signal"])
        self.assertEqual(result.evidence, [])

    def test_whitespace_file_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blank.log"
            path.write_text(" \n\t\n\n", encoding="utf-8")
            code, out, err = run_main([str(path)])
        self.assertEqual(code, 0, err)
        self.assertIn("category: unknown", out)
        self.assertIn("no taxonomy signal", out)
        self.assertNotIn("Traceback", err)


class LargeLogsTest(unittest.TestCase):
    def test_in_memory_log_is_capped(self) -> None:
        text = "FAIL src/a.test.ts\n" + ("noise line\n" * 200_000)
        self.assertGreater(len(text.encode()), diagnose.MAX_BYTES)
        result = diagnose.classify(text)
        self.assertTrue(result.truncated)
        self.assertEqual(result.category, "test")
        self.assertLessEqual(len(result.evidence), diagnose.MAX_EVIDENCE)
        self.assertEqual(result.scores["test"], 6)

    def test_file_reader_keeps_the_tail_and_redacts_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "huge.log"
            with path.open("wb") as handle:
                handle.write(b"FAIL src/a.test.ts\n")
                handle.write(b"n\n" * 200_000)
                handle.write(b"MIDDLEMARKER\n")
                handle.write(b"n\n" * 1_000_000)
                handle.write(b"TAILMARKER " + TOKEN.encode() + b"\n")
            self.assertGreater(path.stat().st_size, diagnose.MAX_BYTES)
            text, truncated = diagnose.read_log_text(path)
            code, out, err = run_main([str(path), "--format", "json"])
        self.assertTrue(truncated)
        self.assertIn("FAIL src/a.test.ts", text)
        self.assertIn("TAILMARKER", text)
        self.assertNotIn("MIDDLEMARKER", text)
        self.assertIn("omitted middle of log", text)
        self.assertLessEqual(len(text.encode()), diagnose.MAX_BYTES)
        self.assertEqual(code, 0, err)
        report = json.loads(out)
        self.assertTrue(report["truncated"])
        self.assertEqual(report["category"], "test")
        self.assertNotIn(TOKEN, out)
        self.assertIn("TAILMARKER", text)

    def test_runner_kills_a_huge_stdout(self) -> None:
        code = (
            "import sys\n"
            "sys.stdout.buffer.write(b'FAIL src/a.test.ts\\n')\n"
            "sys.stdout.buffer.write(b'n\\n' * 1200000)\n"
            "sys.stdout.buffer.write(b'TAILMARKER\\n')\n"
        )
        result = diagnose.default_runner([sys.executable, "-c", code])
        self.assertTrue(result.truncated)
        self.assertIn("FAIL src/a.test.ts", result.stdout)
        self.assertIn("TAILMARKER", result.stdout)
        self.assertIn("omitted middle of log", result.stdout)
        self.assertLessEqual(len(result.stdout.encode()), diagnose.MAX_BYTES)


class RedactionTest(unittest.TestCase):
    def test_secret_shapes_are_masked(self) -> None:
        raw = (
            f"FAIL src/a.test.ts Authorization: Bearer {TOKEN} "
            f"password=example-value-not-real token={JWT}\n"
        )
        result = diagnose.classify(raw)
        blob = json.dumps(result.evidence)
        self.assertEqual(result.category, "test")
        self.assertNotIn(TOKEN, blob)
        self.assertNotIn(JWT, blob)
        self.assertNotIn("example-value-not-real", blob)
        self.assertIn("[REDACTED", blob)
        only = diagnose.classify(f"Authorization: Bearer {TOKEN}\n")
        only_blob = json.dumps(only.evidence)
        self.assertNotIn(TOKEN, only_blob)
        self.assertIn("[REDACTED", only_blob)
        again = diagnose.redact(diagnose.redact(raw))
        self.assertEqual(again, diagnose.redact(raw))

    def test_permission_scope_and_env_names_stay(self) -> None:
        scope = "The job was not granted id-token: write."
        self.assertEqual(diagnose.redact(scope), scope)
        self.assertIn(
            "NODE_AUTH_TOKEN is empty",
            diagnose.redact("NODE_AUTH_TOKEN is empty"),
        )
        self.assertEqual(
            diagnose.redact("x-api-key: write"),
            "x-api-key: write",
        )

    def test_more_secret_shapes_are_masked(self) -> None:
        samples = {
            "ASIA" + ("0" * 16): "[REDACTED_AWS_ACCESS_KEY]",
            "sk_live_" + ("a" * 24): "[REDACTED_API_KEY]",
            "AIza" + ("b" * 35): "[REDACTED_API_KEY]",
            "npm_" + ("c" * 36): "[REDACTED_NPM_TOKEN]",
            "pypi-" + ("d" * 32): "[REDACTED_PYPI_TOKEN]",
            "dckr_pat_" + ("e" * 32): "[REDACTED_DOCKER_TOKEN]",
            "hf_" + ("f" * 32): "[REDACTED_HF_TOKEN]",
        }
        slack = (
            "https://hooks.slack.com/services/"
            + "T" + ("0" * 8)
            + "/B" + ("0" * 8)
            + "/" + ("X" * 24)
        )
        samples[slack] = "[REDACTED_SLACK_WEBHOOK]"
        for secret, marker in samples.items():
            cleaned = diagnose.redact("value " + secret + " tail")
            self.assertNotIn(secret, cleaned)
            self.assertIn(marker, cleaned)
            self.assertEqual(diagnose.redact(cleaned), cleaned)
        self.assertNotIn(
            "example-client-secret-value",
            diagnose.redact("client_secret=example-client-secret-value"),
        )
        self.assertNotIn(
            "example-header-secret",
            diagnose.redact("x-api-key: example-header-secret"),
        )

    def test_classify_redacts_all_secret_shapes_not_just_gate_subset(self) -> None:
        secret_cases = [
            ("sk-proj", "sk-proj-abcdef1234567890", "AssertionError: key sk-proj-abcdef1234567890"),
            ("sk-ant", "sk-ant-api03-abcdef1234567890", "AssertionError: key sk-ant-api03-abcdef1234567890"),
            ("gho_", "gho_1234567890abcdef", "AssertionError: token gho_1234567890abcdef"),
            ("ghs_", "ghs_1234567890abcdef", "AssertionError: token ghs_1234567890abcdef"),
            ("glpat-", "glpat-1234567890abcdef", "AssertionError: token glpat-1234567890abcdef"),
            ("ASIA", "ASIA0123456789ABCDEF", "AssertionError: key ASIA0123456789ABCDEF"),
            ("AIza", "AIzaSyA1234567890123456789012345", "AssertionError: key AIzaSyA1234567890123456789012345"),
            ("pypi-", "pypi-1234567890abcdef123456", "AssertionError: token pypi-1234567890abcdef123456"),
            ("dckr_pat_", "dckr_pat_1234567890abcdef1234", "AssertionError: token dckr_pat_1234567890abcdef1234"),
            ("hf_", "hf_1234567890abcdef1234567890", "AssertionError: token hf_1234567890abcdef1234567890"),
            ("colon_api_key", "supersecretvalue123", "AssertionError: x-api-key: supersecretvalue123"),
            ("colon_password", "supersecretpass99", "AssertionError: password: supersecretpass99"),
            ("basic_auth", "dXNlcjpwYXNzMTIz", "AssertionError: Authorization: Basic dXNlcjpwYXNzMTIz"),
            ("upper_bearer", "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456", "AssertionError: AUTHORIZATION: BEARER ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"),
            ("json_secret", "supersecret999", 'AssertionError: {"api_key": "supersecret999", "password": "hunter2"}'),
            ("unknown_last_line", "unknownsecret777", "unclassified failure with api_key: unknownsecret777"),
        ]
        for label, secret, line in secret_cases:
            result = diagnose.classify(line + "\n")
            blob = json.dumps(result.evidence)
            self.assertNotIn(secret, blob, f"secret leaked in classify(): {label}")
            self.assertIn("[REDACTED", blob, f"missing redaction marker: {label}")

        pem = (
            "-----BEGIN RSA PRIVATE KEY-----\n"
            "MIIEpAIBAAKCAQEA7fakebodyline1234567890\n"
            "-----END RSA PRIVATE KEY-----\n"
        )
        redacted_pem = diagnose.redact(pem)
        self.assertNotIn("MIIEpAIBAAKCAQEA7fakebodyline1234567890", redacted_pem)
        self.assertEqual(diagnose.redact(redacted_pem), redacted_pem)

    def test_loader_rejects_a_secret_without_echoing_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_fixture(
                root,
                "leaky-log",
                valid_meta("leaky-log"),
                SYNTHETIC + f"Authorization: Bearer {TOKEN}\n",
            )
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixtures(root / "gha")
        message = str(ctx.exception)
        self.assertNotIn(TOKEN, message)
        self.assertIn("forbidden", message)

    def test_loader_rejects_an_oversized_fixture_before_reading_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = write_fixture(
                root,
                "too-big",
                valid_meta("too-big"),
                SYNTHETIC,
            )
            log_path = directory / "log.txt"
            with log_path.open("ab") as handle:
                handle.truncate(diagnose.MAX_BYTES + 1)
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(directory)
        self.assertNotIn(TOKEN, str(ctx.exception))
        self.assertIn("larger than", str(ctx.exception))


class FixtureMetadataTest(unittest.TestCase):
    def test_missing_directory(self) -> None:
        with self.assertRaises(diagnose.CorpusError) as ctx:
            diagnose.load_fixtures(Path("/tmp/ci-doctor-missing-fixtures-dir"))
        self.assertIn("not found", str(ctx.exception))

    def test_bad_meta_shapes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "gha" / "bad-meta"
            root.mkdir(parents=True)
            (root / "log.txt").write_text(SYNTHETIC + "exit 1\n", encoding="utf-8")
            (root / "meta.json").write_text("{", encoding="utf-8")
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(root)
            self.assertIn("not valid JSON", str(ctx.exception))

            (root / "meta.json").write_text(
                json.dumps(valid_meta("bad-meta", redacted=False)),
                encoding="utf-8",
            )
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(root)
            self.assertIn("redacted must be true", str(ctx.exception))

            (root / "meta.json").write_text(
                json.dumps(valid_meta("other-id")),
                encoding="utf-8",
            )
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(root)
            self.assertIn("does not match", str(ctx.exception))

            (root / "meta.json").write_text(
                json.dumps(valid_meta("bad-meta", notes="too short")),
                encoding="utf-8",
            )
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(root)
            self.assertIn("notes", str(ctx.exception))

    def test_whitespace_fixture_log_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = write_fixture(
                Path(tmp),
                "blank-fixture",
                valid_meta("blank-fixture"),
                " \n\t\n",
            )
            with self.assertRaises(diagnose.CorpusError) as ctx:
                diagnose.load_fixture(directory)
        self.assertIn("empty", str(ctx.exception))


class AmbiguousSignalsTest(unittest.TestCase):
    def test_equal_scores_become_unknown(self) -> None:
        text = "does not have permission\nNODE_AUTH_TOKEN is empty\n"
        result = diagnose.classify(text)
        self.assertEqual(result.category, "unknown")
        self.assertEqual(result.confidence, 0.42)
        self.assertEqual(result.confidence_level, "low")
        self.assertEqual(result.alternates, ["env", "permissions"])
        self.assertTrue(any(signal.startswith("tie between") for signal in result.signals))

    def test_close_call_caps_confidence(self) -> None:
        clear = diagnose.classify("AssertionError: expected 200\n")
        close = diagnose.classify(
            "AssertionError: expected 200\nThe runner has received a shutdown signal\n"
        )
        self.assertEqual(close.category, "test")
        self.assertEqual(close.confidence, 0.64)
        self.assertIn("infra", close.alternates)
        self.assertLess(close.confidence, clear.confidence)
        self.assertEqual(clear.confidence_level, "high")
        self.assertEqual(close.confidence_level, "medium")

    def test_truncated_log_keeps_the_tail_signal(self) -> None:
        text = ("noise line\n" * 200_000) + "FAIL src/hidden.test.ts\n"
        self.assertGreater(len(text.encode()), diagnose.MAX_BYTES)
        result = diagnose.classify(text)
        self.assertTrue(result.truncated)
        self.assertEqual(result.category, "test")
        self.assertIn("FAIL path line", result.signals)
        self.assertTrue(any("hidden.test.ts" in hit["text"] for hit in result.evidence))

    def test_green_job_cannot_outrank_the_failed_step(self) -> None:
        text = (
            "lint\tSetup\t2026-10-26T01:14:22.1038427Z suspected flake\n"
            "lint\tSetup\t2026-10-26T01:14:22.2038427Z The job succeeded.\n"
            "build\tTest\t2026-10-26T01:14:23.1038427Z AssertionError: expected 200\n"
            "build\tTest\t2026-10-26T01:14:23.2038427Z "
            "##[error]Process completed with exit code 1.\n"
        )
        result = diagnose.classify(text)
        self.assertEqual(result.category, "test")
        self.assertNotIn("suspected flake", result.signals)
        self.assertNotIn("flake", result.alternates)


class GhPathsTest(unittest.TestCase):
    def test_missing_binary_has_no_traceback(self) -> None:
        with self.assertRaises(diagnose.GhError) as ctx:
            diagnose.default_runner(["/nonexistent/gh-not-installed"])
        self.assertIn("not installed", str(ctx.exception))
        self.assertNotIn("Traceback", str(ctx.exception))

        with self.assertRaises(diagnose.GhError) as ctx:
            diagnose.ensure_gh_ready(
                lambda _argv: diagnose.CommandResult(0, "", ""),
                lambda _name: None,
            )
        self.assertIn("not installed", str(ctx.exception))

    def test_logged_out_does_not_fetch_or_leak_stderr(self) -> None:
        calls: list[list[str]] = []

        def unauth(argv: list[str]) -> diagnose.CommandResult:
            calls.append(argv)
            return diagnose.CommandResult(1, "", "You are not logged into any GitHub hosts")

        request = diagnose.parse_run_request(None, "123456789", "example-org/example-app")
        with self.assertRaises(diagnose.GhError) as ctx:
            diagnose.fetch_failed_log(
                request,
                runner=unauth,
                which=lambda _name: "/usr/bin/gh",
            )
        message = str(ctx.exception)
        self.assertIn("not logged in", message)
        self.assertNotIn("not logged into", message)
        self.assertNotIn("Traceback", message)
        self.assertEqual(calls, [["gh", "auth", "status"]])

    def test_truncated_nonzero_fetch_is_kept(self) -> None:
        def runner(argv: list[str]) -> diagnose.CommandResult:
            if argv[:3] == ["gh", "auth", "status"]:
                return diagnose.CommandResult(0, "", "")
            return diagnose.CommandResult(-9, "FAIL src/a.test.ts\nExpected: 1\n", "", True)

        request = diagnose.parse_run_request(None, "55", "example-org/example-app")
        fetched = diagnose.fetch_failed_log(
            request,
            runner=runner,
            which=lambda _name: "/usr/bin/gh",
        )
        report = diagnose.build_report(fetched.text, truncated=fetched.truncated)
        self.assertTrue(fetched.truncated)
        self.assertTrue(report["truncated"])
        self.assertEqual(report["category"], "test")

    def test_malformed_url_and_missing_repo(self) -> None:
        code, _out, err = run_main(
            ["--run-url", "https://example.com/not-a-run", "--dry-run"]
        )
        self.assertEqual(code, 2)
        self.assertIn("Could not read", err)
        self.assertNotIn("Traceback", err)

        code, _out, err = run_main(["--run-id", "123456789"])
        self.assertEqual(code, 2)
        self.assertIn("--repo", err)
        self.assertNotIn("Traceback", err)

        code, _out, err = run_main(["--run-id", "abc", "--repo", "example-org/example-app"])
        self.assertEqual(code, 2)
        self.assertIn("numeric", err)

        with self.assertRaises(diagnose.GhError):
            diagnose.parse_run_request("not a url", None, None)

    def test_dry_run_and_self_check(self) -> None:
        url = "https://github.com/example-org/example-app/actions/runs/123456789/job/42"
        code, out, err = run_main(["--run-url", url, "--dry-run"])
        self.assertEqual(code, 0, err)
        self.assertIn(
            "gh run view 123456789 --repo example-org/example-app --log-failed",
            out,
        )
        self.assertNotIn("--job", out)
        self.assertNotIn("Traceback", err)

        code, out, err = run_main(["--self-check"])
        self.assertEqual(code, 0, err)
        self.assertIn("self-check: ok", err)
        self.assertEqual(out, "")

        code, _out, err = run_main(["--dry-run"])
        self.assertEqual(code, 2)
        self.assertIn("--dry-run", err)


class EncodingTest(unittest.TestCase):
    def test_non_ascii_lines(self) -> None:
        result = diagnose.classify("FAIL src/健康.test.ts 期望值与实际值不一致\n")
        self.assertEqual(result.category, "test")
        blob = json.dumps(result.evidence, ensure_ascii=False)
        self.assertIn("健康", blob)
        self.assertIn("期望值与实际值不一致", blob)
        unknown = diagnose.classify("没有匹配到分类\n")
        self.assertEqual(unknown.category, "unknown")
        unknown_blob = json.dumps(unknown.evidence, ensure_ascii=False)
        self.assertIn("没有匹配到分类", unknown_blob)

    def test_invalid_utf8_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odd.log"
            path.write_bytes(b"FAIL src/a.test.ts\n\xff\xfe not utf8\n")
            text, truncated = diagnose.read_log_text(path)
            code, out, err = run_main([str(path)])
        self.assertFalse(truncated)
        self.assertIn("FAIL src/a.test.ts", text)
        self.assertIn("\ufffd", text)
        self.assertEqual(diagnose.classify(text).category, "test")
        self.assertEqual(code, 0, err)
        self.assertIn("category: test", out)


class CorpusFixturesTest(unittest.TestCase):
    def test_published_fixtures_still_match(self) -> None:
        fixtures = diagnose.load_fixtures(ROOT / "fixtures" / "gha")
        self.assertGreaterEqual(len(fixtures), 251)
        for fixture in fixtures:
            report = diagnose.diagnose_fixture(fixture)
            self.assertTrue(
                report["label_match"],
                f"{report['id']} classified as {report['category']}",
            )

    def test_canceled_and_bare_unknowns(self) -> None:
        for fixture_id in ("canceled-step-unknown", "bare-exit-unknown"):
            fixture = diagnose.load_fixture(ROOT / "fixtures" / "gha" / fixture_id)
            report = diagnose.diagnose_fixture(fixture)
            self.assertEqual(report["category"], "unknown")
            self.assertEqual(report["confidence_level"], "low")
            self.assertTrue(report["label_match"])
            self.assertLess(float(report["confidence"]), 0.6)

    def test_near_miss_fixtures_stay_label_blind(self) -> None:
        expected = {
            "timeout-and-assertion-unknown": ("unknown", ["flake", "test"], 0.42),
            "empty-token-and-permission-unknown": ("unknown", ["env", "permissions"], 0.42),
            "force-push-refusal-only-unknown": ("unknown", [], None),
            "cache-eacces-unknown": ("unknown", [], None),
            "bare-http-403": ("permissions", [], None),
            "phpunit-assert-failed": ("test", [], None),
            "poetry-lock-and-assertion-unknown": ("unknown", ["deps", "test"], 0.42),
            "oom-and-permission-unknown": ("unknown", ["infra", "permissions"], 0.42),
            "oidc-role-and-empty-arn-unknown": ("unknown", ["env", "permissions"], 0.42),
            "checkout-tls-verify-flake": ("flake", [], None),
            "checkout-tls-and-assertion-unknown": ("unknown", ["flake", "test"], 0.42),
            "external-dataset-host-flake": ("flake", [], None),
            "dataset-and-assertion-unknown": ("unknown", ["flake", "test"], 0.42),
            "mcr-pull-egress-blocked": ("infra", [], None),
            "ghcr-pull-io-timeout": ("infra", [], None),
            "egress-and-permission-unknown": ("unknown", ["infra", "permissions"], 0.42),
            "checkout-tls-hook-cascade-flake": ("flake", [], None),
            "checkout-hook-only-unknown": ("unknown", [], None),
            "multi-job-one-step-failed": ("test", [], None),
            "multi-job-green-noise-unknown": ("unknown", [], None),
            "registry-pull-auth-denied": ("permissions", [], None),
            "registry-auth-and-egress-unknown": ("unknown", ["infra", "permissions"], 0.42),
            "service-healthcheck-timeout-flake": ("flake", [], None),
            "helm-healthcheck-timeout-flake": ("flake", [], None),
            "healthcheck-and-assertion-unknown": ("unknown", ["flake", "test"], 0.42),
            "external-host-chronic-flake": ("flake", [], None),
            "bundler-lockfile-out-of-date": ("deps", [], None),
            "go-sum-checksum-mismatch": ("deps", [], None),
            "cargo-lock-needs-update": ("deps", [], None),
            "dns-name-resolution-infra": ("infra", [], None),
            "actions-cache-restore-corrupt": ("infra", [], None),
            "cache-eacces-and-lockfile-unknown": ("unknown", ["deps", "infra"], 0.42),
            "registry-rate-and-auth-unknown": ("unknown", ["flake", "permissions"], 0.42),
            "docker-pull-rate-limit-flake": ("flake", [], None),
            "kernel-oom-killed-infra": ("infra", [], None),
            "runner-arch-mismatch-infra": ("infra", [], None),
            "node-engine-mismatch-env": ("env", [], None),
            "econnreset-and-assertion-unknown": ("unknown", ["flake", "test"], 0.42),
        }
        weak_or_competing = {
            "bare-http-403",
            "actions-cache-restore-corrupt",
            "checkout-tls-hook-cascade-flake",
        }
        for fixture_id, (category, alternates, confidence) in expected.items():
            fixture = diagnose.load_fixture(ROOT / "fixtures" / "gha" / fixture_id)
            report = diagnose.diagnose_fixture(fixture)
            self.assertEqual(report["category"], category, fixture_id)
            self.assertEqual(report["alternates"], alternates, fixture_id)
            self.assertTrue(report["label_match"], fixture_id)
            if confidence is not None:
                self.assertEqual(report["confidence"], confidence, fixture_id)
            elif category == "unknown":
                self.assertLess(float(report["confidence"]), 0.6, fixture_id)
            elif fixture_id in weak_or_competing:
                self.assertLess(float(report["confidence"]), 0.8, fixture_id)
            else:
                self.assertGreaterEqual(float(report["confidence"]), 0.8, fixture_id)
        phpunit = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "phpunit-assert-failed")
        )
        self.assertIn("PHPUnit assertion failed", phpunit["signals"])
        self.assertNotIn("pytest FAILED line", phpunit["signals"])
        checkout = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "checkout-tls-verify-flake")
        )
        self.assertEqual(
            checkout["signals"],
            ["checkout TLS certificate verification failed"],
        )
        dataset = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "external-dataset-host-flake")
        )
        self.assertEqual(
            dataset["signals"],
            ["external dataset or host dependency failed"],
        )
        registry = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "mcr-pull-egress-blocked")
        )
        self.assertEqual(registry["signals"], ["registry pull or egress blocked"])
        rate_limit = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "docker-rate-limit-flake")
        )
        self.assertNotIn("registry pull or egress blocked", rate_limit["signals"])
        cascade = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "checkout-tls-hook-cascade-flake"
            )
        )
        self.assertIn(
            "downstream hook did not run after checkout", cascade["signals"]
        )
        self.assertNotIn("test", cascade["alternates"])
        green = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "multi-job-green-noise-unknown"
            )
        )
        self.assertNotIn("suspected flake", green["signals"])
        auth = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "registry-pull-auth-denied")
        )
        self.assertNotIn("registry pull or egress blocked", auth["signals"])
        health = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "service-healthcheck-timeout-flake"
            )
        )
        self.assertEqual(health["signals"], ["service health check timed out"])
        chronic = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "external-host-chronic-flake")
        )
        self.assertNotIn("flake or flaky wording", chronic["signals"])
        dns = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "dns-name-resolution-infra")
        )
        self.assertEqual(dns["signals"], ["DNS name resolution failed"])
        self.assertNotIn("permissions", dns["alternates"])
        cache = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "actions-cache-restore-corrupt"
            )
        )
        self.assertEqual(cache["signals"], ["actions cache restore failed"])
        self.assertNotIn("deps", cache["alternates"])
        compose = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "compose-db-url-unset")
        )
        self.assertEqual(compose["category"], "env")
        self.assertNotIn("service health check timed out", compose["signals"])
        layer = diagnose.classify(
            "failed to compute cache key: layer does not exist\n"
        )
        self.assertEqual(layer.category, "infra")
        self.assertNotIn("pytest FAILED line", layer.signals)
        ignored = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "continue-on-error-lockfile-deps"
            )
        )
        self.assertNotIn("suspected flake", ignored["signals"])
        rate = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "docker-pull-rate-limit-flake")
        )
        self.assertEqual(rate["signals"], ["registry pull rate limit"])
        maven = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "maven-dependencies-unresolved-deps"
            )
        )
        self.assertEqual(
            maven["signals"], ["Maven could not resolve project dependencies"]
        )
        cargo_net = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "cargo-registry-network-flake")
        )
        self.assertEqual(cargo_net["category"], "flake")
        self.assertNotIn("Cargo lockfile could not select a version", cargo_net["signals"])
        compile_fail = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "cargo-type-mismatch-test")
        )
        self.assertIn("compiler rejected the crate", compile_fail["signals"])
        self.assertEqual(compile_fail["category"], "test")
        nix = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "nix-flake-output-missing-deps")
        )
        self.assertEqual(nix["category"], "deps")
        self.assertNotIn("flake or flaky wording", nix["signals"])
        linker = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "rust-linker-oom-infra")
        )
        self.assertEqual(linker["category"], "infra")
        self.assertIn("test", linker["alternates"])
        self.assertIn("linker ran out of memory", linker["signals"])
        yarn = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "yarn-berry-immutable-deps")
        )
        self.assertEqual(yarn["category"], "deps")
        pull = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "image-pull-unauthorized-permissions"
            )
        )
        self.assertEqual(pull["category"], "permissions")
        self.assertNotIn("container image tag was not found", pull["signals"])
        signing = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "codesign-cert-missing-env")
        )
        self.assertEqual(signing["category"], "env")
        expired = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "provisioning-profile-expired-env"
            )
        )
        self.assertIn("provisioning profile is expired", expired["signals"])
        self.assertNotIn("Apple signing material is missing", expired["signals"])

    def test_job_limit_is_not_a_step_timeout(self) -> None:
        cases = {
            "job-max-execution-time-infra": ("infra", "job exceeded its execution limit"),
            "step-timeout-minutes-flake": ("flake", "step timed out after its limit"),
            "bare-exit-137-infra": ("infra", "process exited with code 137"),
            "no-runners-available-infra": (
                "infra",
                "self-hosted runner is offline or unlabeled",
            ),
            "playwright-browser-missing-deps": (
                "deps",
                "Playwright browser is not installed",
            ),
            "playwright-browser-download-flake": ("flake", "browser download failed"),
            "terraform-provider-lock-deps": (
                "deps",
                "Terraform provider lock is inconsistent",
            ),
            "pnpm-tarball-integrity-deps": (
                "deps",
                "pnpm tarball integrity check failed",
            ),
            "cypress-binary-download-flake": ("flake", "browser download failed"),
            "git-lfs-budget-exceeded-permissions": (
                "permissions",
                "Git LFS budget was exceeded",
            ),
            "git-lfs-smudge-failed-env": ("env", "git-lfs smudge filter failed"),
            "matrix-cancel-sibling-unknown": ("unknown", "no taxonomy signal"),
        }
        for fixture_id, (category, signal) in cases.items():
            report = diagnose.diagnose_fixture(
                diagnose.load_fixture(ROOT / "fixtures" / "gha" / fixture_id)
            )
            self.assertEqual(report["category"], category, fixture_id)
            self.assertIn(signal, report["signals"], fixture_id)
        tied = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "job-timeout-and-assertion-unknown"
            )
        )
        self.assertEqual(tied["category"], "unknown")
        self.assertEqual(tied["alternates"], ["infra", "test"])
        kernel = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "kernel-oom-killed-infra")
        )
        self.assertNotIn("process exited with code 137", kernel["signals"])
        state = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "terraform-state-lock-flake")
        )
        self.assertEqual(state["category"], "flake")
        self.assertNotIn("Terraform provider lock is inconsistent", state["signals"])

    def test_feed_and_host_limits_stay_apart(self) -> None:
        cases = {
            "docker-build-context-too-large-infra": (
                "infra",
                "Docker build context is too large",
            ),
            "buildx-cache-export-failed-infra": ("infra", "BuildKit cache export failed"),
            "helm-upgrade-deadline-flake": ("flake", "context deadline exceeded"),
            "nuget-feed-503-flake": ("flake", "package index returned 503"),
            "nuget-feed-unauthorized-permissions": (
                "permissions",
                "package feed or coverage token was rejected",
            ),
            "cargo-crates-io-rate-limit-flake": ("flake", "registry returned 429"),
            "cargo-crate-yanked-deps": ("deps", "crate version is yanked"),
            "codecov-token-missing-env": ("env", "coverage upload token is missing"),
            "codecov-upload-timeout-flake": ("flake", "coverage upload timed out"),
            "macos-quarantine-blocked-permissions": (
                "permissions",
                "downloaded tool is quarantined",
            ),
            "macos-sip-blocked-infra": (
                "infra",
                "System Integrity Protection blocked the write",
            ),
            "dependabot-word-only-unknown": ("unknown", "no taxonomy signal"),
        }
        for fixture_id, (category, signal) in cases.items():
            report = diagnose.diagnose_fixture(
                diagnose.load_fixture(ROOT / "fixtures" / "gha" / fixture_id)
            )
            self.assertEqual(report["category"], category, fixture_id)
            self.assertIn(signal, report["signals"], fixture_id)
        yanked = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "cargo-crate-yanked-deps")
        )
        self.assertNotIn("registry returned 429", yanked["signals"])
        rate = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "cargo-crates-io-rate-limit-flake"
            )
        )
        self.assertNotIn("crate version is yanked", rate["signals"])

    def test_registry_deny_is_not_a_throttle(self) -> None:
        deny = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "ecr-pull-denied-permissions")
        )
        self.assertEqual(deny["category"], "permissions")
        self.assertIn("cloud API denied the action", deny["signals"])
        self.assertNotIn("registry returned 429", deny["signals"])
        throttled = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "codeartifact-429-flake")
        )
        self.assertEqual(throttled["category"], "flake")
        self.assertNotIn("cloud API denied the action", throttled["signals"])
        yanked = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "gem-version-yanked-deps")
        )
        self.assertEqual(yanked["category"], "deps")
        self.assertNotIn("package index returned 503", yanked["signals"])
        concurrency = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "concurrency-cancel-unknown")
        )
        self.assertEqual(concurrency["category"], "unknown")
        self.assertIn("concurrency group canceled the run", concurrency["signals"])
        matrix = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "matrix-cancel-sibling-unknown")
        )
        self.assertEqual(matrix["signals"], ["no taxonomy signal"])
        paths = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "next-static-path-collision-test"
            )
        )
        self.assertEqual(paths["category"], "test")
        self.assertIn("static export paths collide", paths["signals"])

    def test_pod_and_database_limits_stay_apart(self) -> None:
        pull = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "kube-image-pull-backoff-infra")
        )
        self.assertEqual(pull["category"], "infra")
        self.assertNotIn("container is crash-looping", pull["signals"])
        loop = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "kube-crashloop-backoff-test")
        )
        self.assertEqual(loop["category"], "test")
        locked = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "sqlite-database-locked-flake")
        )
        self.assertEqual(locked["category"], "flake")
        clients = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "postgres-too-many-clients-infra")
        )
        self.assertEqual(clients["category"], "infra")
        self.assertNotIn("database file is locked", clients["signals"])
        gated = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "huggingface-gated-model-permissions"
            )
        )
        self.assertEqual(gated["category"], "permissions")
        self.assertNotIn("model hub rate limit", gated["signals"])
        state = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "terraform-state-lock-flake")
        )
        self.assertEqual(state["category"], "flake")
        self.assertNotIn("Terraform provider lock is inconsistent", state["signals"])

    def test_publish_and_cache_auth_stay_apart(self) -> None:
        provenance = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "npm-provenance-required-permissions"
            )
        )
        self.assertEqual(provenance["category"], "permissions")
        unpublished = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "github-packages-unpublished-deps"
            )
        )
        self.assertEqual(unpublished["category"], "deps")
        self.assertNotIn("GitHub Packages rejected the publish", unpublished["signals"])
        denied = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "turbo-remote-unauthorized-permissions"
            )
        )
        self.assertEqual(denied["category"], "permissions")
        missed = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "nx-remote-cache-unreachable-infra"
            )
        )
        self.assertEqual(missed["category"], "infra")
        self.assertNotIn("remote cache rejected the token", missed["signals"])
        gate = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "sonar-quality-gate-failed-test"
            )
        )
        self.assertEqual(gate["category"], "test")
        auth = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "mongodb-auth-failed-permissions")
        )
        refused = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "mongodb-connection-refused-flake"
            )
        )
        self.assertEqual(auth["category"], "permissions")
        self.assertEqual(refused["category"], "flake")

    def test_notify_and_migrate_shapes_stay_apart(self) -> None:
        missing = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "slack-webhook-404-env")
        )
        limited = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "slack-rate-limit-flake")
        )
        self.assertEqual(missing["category"], "env")
        self.assertEqual(limited["category"], "flake")
        self.assertNotIn("Slack API rate limit", missing["signals"])
        drift = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "prisma-migrate-drift-env")
        )
        down = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "prisma-p1001-flake")
        )
        self.assertEqual(drift["category"], "env")
        self.assertEqual(down["category"], "flake")
        workers = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "cloudflare-workers-auth-permissions"
            )
        )
        self.assertEqual(workers["category"], "permissions")
        self.assertNotIn("CDN returned 520 from the origin", workers["signals"])
        visual = diagnose.diagnose_fixture(
            diagnose.load_fixture(
                ROOT / "fixtures" / "gha" / "visual-snapshot-token-missing-env"
            )
        )
        self.assertEqual(visual["category"], "env")
        self.assertIn("visual snapshot token is missing", visual["signals"])

    def test_compiler_errors_are_not_unknown(self) -> None:
        cases = {
            "javac-cannot-find-symbol-test": ("test", "Java compiler cannot find a symbol"),
            "csharp-type-not-found-test": ("test", "C# compiler rejected the source"),
            "tsc-assignability-test": ("test", "TypeScript compiler rejected the source"),
            "clang-undeclared-identifier-test": ("test", "C or C++ name was not declared"),
            "gcc-undeclared-identifier-test": ("test", "C or C++ name was not declared"),
            "msbuild-targeting-pack-missing-env": (
                "env",
                ".NET reference assemblies were not found",
            ),
        }
        for fixture_id, (category, signal) in cases.items():
            report = diagnose.diagnose_fixture(
                diagnose.load_fixture(ROOT / "fixtures" / "gha" / fixture_id)
            )
            self.assertEqual(report["category"], category, fixture_id)
            self.assertIn(signal, report["signals"], fixture_id)
        gcc = "main.c:4:5: error: 'widget' undeclared (first use in this function)\n"
        self.assertEqual(diagnose.classify(gcc).category, "test")

    def test_prefilter_needles_are_necessary(self) -> None:
        for fixture in diagnose.load_fixtures(ROOT / "fixtures" / "gha"):
            for line in str(fixture["log_text"]).splitlines():
                lowered = line.lower()
                for index, (_rule, pattern) in enumerate(diagnose.COMPILED):
                    needles = diagnose.NEEDLES[index]
                    if not needles or pattern.search(line) is None:
                        continue
                    self.assertTrue(
                        any(needle in lowered for needle in needles),
                        fixture["id"],
                    )

    def test_npm_signal_order_matches_the_readme(self) -> None:
        fixture = diagnose.load_fixture(ROOT / "fixtures" / "gha" / "npm-test-assertion")
        report = diagnose.diagnose_fixture(fixture)
        self.assertEqual(
            report["signals"],
            [
                "expect(received) mismatch",
                "FAIL path line",
                "expected vs received",
                "Jest tests failed summary",
                "test suite failed summary",
            ],
        )


class SourceLocationTest(unittest.TestCase):
    def _locations(self, text: str) -> list[dict[str, object]]:
        report = diagnose.build_report(text)
        locations = report["locations"]
        self.assertIsInstance(locations, list)
        assert isinstance(locations, list)
        return locations

    def test_compilers_quote_source_not_log_lines(self) -> None:
        samples = {
            "src/App.java:10: error: cannot find symbol\n": ("src/App.java", 10, None),
            "Program.cs(12,5): error CS0246: The type 'Widget' could not be found\n": (
                "Program.cs",
                12,
                5,
            ),
            "src/app.ts(3,5): error TS2322: Type 'string' is not assignable to type 'number'.\n": (
                "src/app.ts",
                3,
                5,
            ),
            "main.cc:8:3: error: use of undeclared identifier 'widget'\n": (
                "main.cc",
                8,
                3,
            ),
            "main.c:4:5: error: 'widget' undeclared (first use in this function)\n": (
                "main.c",
                4,
                5,
            ),
            "error[E0308]: mismatched types\n --> src/main.rs:10:9\n": (
                "src/main.rs",
                10,
                9,
            ),
            "health_test.go:12: got 500, want 200\n": ("health_test.go", 12, None),
            'File "src/app.py", line 15, in helper\n': ("src/app.py", 15, None),
            "src/App.kt:10:5: error: unresolved reference: widget\n": (
                "src/App.kt",
                10,
                5,
            ),
            "App.swift:9:7: error: cannot find 'widget' in scope\n": (
                "App.swift",
                9,
                7,
            ),
            "e: file:///src/App.kt:11:2: Unresolved reference: widget\n": (
                "/src/App.kt",
                11,
                2,
            ),
        }
        for text, (path, line_no, column) in samples.items():
            locations = self._locations(text)
            self.assertTrue(locations, text)
            first = locations[0]
            self.assertEqual(first["path"], path, text)
            self.assertEqual(first["line"], line_no, text)
            self.assertEqual(first["column"], column, text)
            self.assertNotEqual(first["line"], first["window_line"], text)
            step = diagnose.build_report(text)["next_steps"]
            assert isinstance(step, list)
            self.assertIn(path, str(step[0]))
            self.assertIn("not a log position", str(step[0]))

    def test_prefixes_windows_paths_and_negatives(self) -> None:
        ansi = (
            "build\tCompile\t2026-10-26T01:14:22.1038427Z "
            "\x1b[31mC:\\src\\App.cs(12,5): error CS0246: missing Widget\x1b[0m\n"
        )
        first = self._locations(ansi)[0]
        self.assertEqual(first["path"], "C:\\src\\App.cs")
        self.assertEqual(first["line"], 12)
        self.assertEqual(first["column"], 5)
        for text in (
            "2026-10-26T01:14:22.1038427Z Process completed with exit code 1\n",
            "error code: 520\n",
            "https://example.com/a.py:1:1\n",
            "no source here\n",
        ):
            self.assertEqual(self._locations(text), [], text)

    def test_secret_in_a_path_is_not_a_location(self) -> None:
        token = "ghp_" + ("b" * 36)
        text = f'File "src/{token}.py", line 4\nAssertionError: expected 1\n'
        report = diagnose.build_report(text)
        blob = json.dumps(report)
        self.assertNotIn(token, blob)
        locations = report["locations"]
        assert isinstance(locations, list)
        for loc in locations:
            assert isinstance(loc, dict)
            self.assertNotIn("ghp_", str(loc["path"]))

    def test_ascii_window_matches_the_byte_window(self) -> None:
        text = ("n\n" * 1_200_000) + "src/App.java:10: error: cannot find symbol\n"
        span = diagnose.prepare_span(text)
        window, truncated, tail_log = diagnose._window_bytes(text.encode("ascii"))
        expect = diagnose._span_from_window(window, truncated, tail_log)
        self.assertTrue(span.truncated)
        self.assertEqual(span.text, expect.text)
        self.assertEqual(span.tail_log_line, expect.tail_log_line)
        self.assertEqual(span.tail_window_line, expect.tail_window_line)
        self.assertLess(len(span.text.encode()), len(text.encode()))

    def test_tail_log_line_is_not_the_window_line(self) -> None:
        lines = [f"noise {index}\n" for index in range(250_000)]
        lines.append("src/App.java:10: error: cannot find symbol\n")
        text = "".join(lines)
        report = diagnose.build_report(text)
        self.assertTrue(report["truncated"])
        self.assertEqual(report["category"], "test")
        locations = report["locations"]
        assert isinstance(locations, list) and locations
        first = locations[0]
        self.assertEqual(first["path"], "src/App.java")
        self.assertEqual(first["line"], 10)
        self.assertEqual(first["log_line"], 250_001)
        self.assertLess(int(first["window_line"]), int(first["log_line"]))
        self.assertIn("original log line 250001", str(report["next_steps"][0]))

    def test_two_locations_do_not_collapse(self) -> None:
        text = (
            "src/A.java:2: error: cannot find symbol\n"
            "src/B.java:9:4: error: cannot find symbol\n"
        )
        locations = self._locations(text)
        self.assertGreaterEqual(len(locations), 2)
        self.assertIn("2 source locations", str(diagnose.build_report(text)["next_steps"][0]))

    def test_all_fixture_source_locations_are_clean_paths(self) -> None:
        for fixture in diagnose.load_fixtures(ROOT / "fixtures" / "gha"):
            report = diagnose.diagnose_fixture(fixture)
            locations = report["locations"]
            assert isinstance(locations, list)
            for loc in locations:
                assert isinstance(loc, dict)
                path = str(loc["path"])
                self.assertNotIn(" ", path, f"space in path for {fixture['id']}: {path!r}")
                self.assertNotIn("(", path, f"paren in path for {fixture['id']}: {path!r}")
                self.assertFalse(path.startswith(":"), f"leading colon for {fixture['id']}: {path!r}")
        npm = diagnose.diagnose_fixture(
            diagnose.load_fixture(ROOT / "fixtures" / "gha" / "npm-test-assertion")
        )
        locs = npm["locations"]
        assert isinstance(locs, list) and locs
        self.assertEqual(locs[0]["path"], "src/api/health.test.ts")
        self.assertEqual(locs[0]["line"], 18)
        self.assertEqual(locs[0]["column"], 28)

        ansi_unix = (
            "build\tCompile\t2026-10-26T01:14:22.1038427Z "
            "\x1b[31msrc/App.java:10: error: cannot find symbol\x1b[0m\n"
        )
        unix_locs = self._locations(ansi_unix)
        self.assertTrue(unix_locs)
        self.assertEqual(unix_locs[0]["path"], "src/App.java")
        self.assertEqual(unix_locs[0]["line"], 10)

    def test_carriage_return_progress_bars_do_not_corrupt_tail_log_line(self) -> None:
        cr_log = (
            ("progress 1%\rprogress 2%\r" * 10_000)
            + "\n"
            + ("noise line padding text\n" * 100_000)
            + "src/App.java:10: error: cannot find symbol\n"
        )
        report = diagnose.build_report(cr_log)
        self.assertTrue(report["truncated"])
        locations = report["locations"]
        assert isinstance(locations, list) and locations
        true_line = cr_log[: cr_log.index("src/App.java")].count("\n") + 1
        self.assertEqual(locations[0]["log_line"], true_line)


class ScoringAndRobustnessTest(unittest.TestCase):
    def test_exit_code_1_does_not_degrade_clean_high_confidence(self) -> None:
        with_exit = diagnose.classify(
            "src/App.java:10: error: cannot find symbol\n"
            "##[error]Process completed with exit code 1.\n"
        )
        self.assertEqual(with_exit.category, "test")
        self.assertEqual(with_exit.confidence_level, "high")
        self.assertGreaterEqual(with_exit.confidence, 0.8)

    def test_continue_on_error_prose_does_not_swallow_rest_of_log(self) -> None:
        text = (
            "Note: step uses continue-on-error in matrix\n"
            "AssertionError: expected 1 got 2\n"
        )
        result = diagnose.classify(text)
        self.assertEqual(result.category, "test")

    def test_adversarial_noisy_logs_do_not_false_positive_broad_rules(self) -> None:
        cases = [
            ("npm.pkg.github.com + pytest", "Installing from https://npm.pkg.github.com/org\nFAILED tests/test_app.py::test_x\n", "test"),
            ("mypy_cache restore + pytest", "Restored cache .mypy_cache successfully\nFAILED tests/test_app.py::test_x\n", "test"),
            ("sparse-checkout ok + go fail", "git sparse-checkout set src/\n--- FAIL: TestX (0.01s)\n", "test"),
            ("upload-artifact warn + pytest", "FAILED tests/test_app.py::test_x\nWarning: No files were found with the provided path: coverage/\n", "test"),
            ("flake.nix + bare exit", "Building flake.nix\n##[error]Process completed with exit code 1.\n", "unknown"),
            ("sentry_auth_token set + fail", "SENTRY_AUTH_TOKEN is configured\nFAIL src/app.test.ts\n", "test"),
            ("sonar.token set + fail", "Using sonar.token from secrets\nFAIL src/app.test.ts\n", "test"),
            ("vm.max_map_count sysctl + fail", "sysctl -w vm.max_map_count=262144\nFAIL src/app.test.ts\n", "test"),
            ("xattr delete quarantine + fail", "xattr -d com.apple.quarantine ./tool\nFAIL src/app.test.ts\n", "test"),
        ]
        for label, text, expected in cases:
            result = diagnose.classify(text)
            self.assertEqual(result.category, expected, f"{label}: got {result.category} scores={result.scores}")

    def test_display_path_uses_posix_separators_and_version_matches_release(self) -> None:
        sample = ROOT / "fixtures" / "gha" / "npm-ci-lockfile-drift" / "log.txt"
        self.assertEqual(diagnose.display_path(sample), "fixtures/gha/npm-ci-lockfile-drift/log.txt")
        self.assertEqual(diagnose.VERSION, "0.21.0")

    def test_required_needles_handles_missing_re_private_parser(self) -> None:
        from unittest import mock
        import re as re_mod
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                import sre_constants  # noqa: F401
                import sre_parse  # noqa: F401
            except ImportError:
                pass

        self.assertEqual(diagnose._required_needles(r"error: cannot find symbol"), ("error: cannot find symbol",))
        with mock.patch.object(re_mod, "_parser", None, create=True):
            self.assertEqual(
                diagnose._required_needles(r"error: cannot find symbol"),
                ("error: cannot find symbol",),
            )
        with mock.patch.object(diagnose._rules_mod, "_regex_internals", return_value=None):
            self.assertIsNone(diagnose._required_needles(r"error: cannot find symbol"))

    def test_scripts_have_no_python310_runtime_union_aliases(self) -> None:
        import ast

        for path in sorted((ROOT / "scripts").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    for sub in ast.walk(node.value):
                        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr):
                            snippet = ast.unparse(node)
                            self.assertNotIn(
                                "None",
                                snippet,
                                f"Python 3.9 incompatible runtime type union in {path}:{node.lineno}: {snippet}",
                            )


if __name__ == "__main__":
    unittest.main()
