"""Unit tests for the Phase 2 composite GitHub Action and CI workflow."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_audit.checks import run_audit  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures"


def _extract_action_python(action_text: str) -> str:
    """Extract the inline Python script executed by action.yml."""
    match = re.search(r"python3 - <<'PY'\n(.*?)\n        PY", action_text, re.DOTALL)
    if not match:
        raise AssertionError("Could not locate inline python3 heredoc in action.yml")
    return textwrap.dedent(match.group(1))


class TestActionAndCI(unittest.TestCase):
    """Validate action.yml, ci.yml, and repository self-audit with CI present."""

    def test_action_metadata_and_env_binding(self) -> None:
        action_text = (REPO_ROOT / "action.yml").read_text(encoding="utf-8")
        self.assertIn('using: "composite"', action_text)
        for field in (
            "path:", "format:", "strict:", "max-lines:", "max-bytes:",
            "ignore:", "python-version:", "write-summary:",
            "exit-code:", "fail-count:", "warn-count:", "info-count:",
        ):
            self.assertIn(field, action_text)
        run_section = action_text.split("run: |", 1)[1]
        self.assertNotIn("${{ inputs.", run_section)

    def test_action_script_outputs_and_summary(self) -> None:
        script = _extract_action_python((REPO_ROOT / "action.yml").read_text(encoding="utf-8"))
        for fixture, expected_rc, expect_fail in (
            ("passing_repo", 0, False),
            ("failing_repo", 1, True),
        ):
            with self.subTest(fixture=fixture), tempfile.TemporaryDirectory() as tmp:
                gh_out = Path(tmp) / "output.txt"
                gh_sum = Path(tmp) / "summary.md"
                env = dict(os.environ)
                env.update({
                    "ACTION_SRC_PATH": str(SRC_DIR),
                    "AUDIT_PATH": str(FIXTURES / fixture),
                    "AUDIT_FORMAT": "markdown",
                    "AUDIT_STRICT": "true",
                    "AUDIT_MAX_LINES": "800",
                    "AUDIT_MAX_BYTES": "46080",
                    "AUDIT_IGNORE": "",
                    "AUDIT_WRITE_SUMMARY": "true",
                    "GITHUB_OUTPUT": str(gh_out),
                    "GITHUB_STEP_SUMMARY": str(gh_sum),
                })
                proc = subprocess.run(
                    [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False
                )
                self.assertEqual(proc.returncode, expected_rc, proc.stderr)
                outputs = dict(
                    line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines() if "=" in line
                )
                self.assertEqual(int(outputs["exit-code"]), expected_rc)
                if expect_fail:
                    self.assertGreater(int(outputs["fail-count"]), 0)
                else:
                    self.assertEqual(int(outputs["fail-count"]), 0)
                    self.assertEqual(int(outputs["warn-count"]), 0)
                summary = gh_sum.read_text(encoding="utf-8")
                self.assertIn("## Antigravity Repo Audit", summary)

    def test_ci_workflow_and_repo_hygiene(self) -> None:
        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for version in ('"3.10"', '"3.11"', '"3.12"'):
            self.assertIn(version, ci_text)
        self.assertIn("python3 -m unittest discover -s tests -v", ci_text)
        self.assertIn("PYTHONPATH=src python3 -m antigravity_audit . --strict", ci_text)
        self.assertIn("uses: ./", ci_text)

        report = run_audit(REPO_ROOT)
        self.assertEqual(report.exit_code(strict=True), 0)
        self.assertFalse(any(f.check_id == "HYGIENE-002" for f in report.findings))


if __name__ == "__main__":
    unittest.main()
