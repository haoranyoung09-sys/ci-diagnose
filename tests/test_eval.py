"""Golden eval against fixture labels. Offline."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "eval_fixtures", ROOT / "scripts" / "eval_fixtures.py"
)
assert SPEC is not None and SPEC.loader is not None
eval_fixtures = importlib.util.module_from_spec(SPEC)
sys.modules["eval_fixtures"] = eval_fixtures
SPEC.loader.exec_module(eval_fixtures)


class EvalScriptTest(unittest.TestCase):
    def test_corpus_scores_perfect(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "eval_fixtures.py")],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("accuracy: 251/251 (1.000)", completed.stdout)
        self.assertIn("mismatches: 0", completed.stdout)
        self.assertIn("offline: true", completed.stdout)
        self.assertNotIn("gh run view", completed.stdout)

    def test_summary_counts_an_off_diagonal(self) -> None:
        matrix = {
            label: {predicted: 0 for predicted in eval_fixtures.CATEGORIES}
            for label in eval_fixtures.CATEGORIES
        }
        matrix["test"]["test"] = 3
        matrix["test"]["flake"] = 1
        matrix["unknown"]["unknown"] = 2
        summary = eval_fixtures.summarize(matrix)
        self.assertEqual(summary["total"], 6)
        self.assertEqual(summary["correct"], 5)
        self.assertAlmostEqual(float(summary["accuracy"]), 5 / 6)

    def test_taxonomy_docs_and_license_stay_in_sync(self) -> None:
        fixture_ids = {
            path.name for path in (ROOT / "fixtures" / "gha").iterdir() if path.is_dir()
        }
        for rel in (
            "fixtures/README.md",
            "skills/ci-doctor/references/taxonomy.md",
            "docs/taxonomy.md",
            "docs/taxonomy.zh-CN.md",
        ):
            text = (ROOT / rel).read_text(encoding="utf-8")
            missing = sorted(fid for fid in fixture_ids if fid not in text)
            self.assertEqual(missing, [], f"{rel} missing fixtures: {missing[:5]}")
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT + No Claude License (MITNC-1.0)", license_text)
        self.assertIn("LicenseRef-MITNC-1.0", license_text)
        skill_text = (ROOT / "skills" / "ci-doctor" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("license: LicenseRef-MITNC-1.0", skill_text)


if __name__ == "__main__":
    unittest.main()
