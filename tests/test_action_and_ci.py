"""Unit tests for the composite GitHub Action runner, annotations, PR comments, and CI."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_audit.action import (  # noqa: E402
    COMMENT_MARKER,
    detect_pr_number,
    format_annotations,
    run_action,
    upsert_pr_comment,
)
from antigravity_audit.checks import AuditReport, Finding, run_audit  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures"


class _FakeHTTPResponse:
    def __init__(self, payload: object) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class TestActionAndCI(unittest.TestCase):
    """Validate action.yml, action.py runner, PR comments, CI workflow, and self-audit."""

    def test_action_metadata_and_env_binding(self) -> None:
        action_text = (REPO_ROOT / "action.yml").read_text(encoding="utf-8")
        self.assertIn('using: "composite"', action_text)
        for field in (
            "path:", "format:", "config:", "strict:", "quiet:",
            "max-lines:", "max-bytes:", "ignore:", "disable:",
            "python-version:", "write-summary:", "annotate:",
            "comment-pr:", "github-token:",
            "exit-code:", "fail-count:", "warn-count:", "info-count:",
        ):
            self.assertIn(field, action_text)
        run_section = action_text.split("run:", 1)[1]
        self.assertNotIn("${{ inputs.", run_section)
        self.assertIn("python3 -m antigravity_audit.action", run_section)

    def test_action_subprocess_outputs_summary_and_annotations(self) -> None:
        for fixture, expected_rc, expect_fail in (
            ("passing_repo", 0, False),
            ("failing_repo", 1, True),
        ):
            with self.subTest(fixture=fixture), tempfile.TemporaryDirectory() as tmp:
                gh_out = Path(tmp) / "output.txt"
                gh_sum = Path(tmp) / "summary.md"
                env = dict(os.environ)
                env.update({
                    "PYTHONPATH": str(SRC_DIR),
                    "AUDIT_PATH": str(FIXTURES / fixture),
                    "AUDIT_FORMAT": "markdown",
                    "AUDIT_STRICT": "true",
                    "AUDIT_ANNOTATE": "true",
                    "AUDIT_WRITE_SUMMARY": "true",
                    "AUDIT_COMMENT_PR": "false",
                    "GITHUB_OUTPUT": str(gh_out),
                    "GITHUB_STEP_SUMMARY": str(gh_sum),
                })
                proc = subprocess.run(
                    [sys.executable, "-m", "antigravity_audit.action"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, expected_rc, proc.stderr)
                outputs = dict(
                    line.split("=", 1) for line in gh_out.read_text(encoding="utf-8").splitlines() if "=" in line
                )
                self.assertEqual(int(outputs["exit-code"]), expected_rc)
                self.assertIn("## Antigravity Repo Audit", gh_sum.read_text(encoding="utf-8"))
                if expect_fail:
                    self.assertGreater(int(outputs["fail-count"]), 0)
                    self.assertIn("::error file=", proc.stdout)
                    self.assertIn("::warning file=", proc.stdout)
                else:
                    self.assertEqual(int(outputs["fail-count"]), 0)
                    self.assertEqual(int(outputs["warn-count"]), 0)
                    self.assertNotIn("::error", proc.stdout)

    def test_format_annotations_escaping_and_root_path(self) -> None:
        report = AuditReport(
            root="/repo",
            files_scanned=1,
            findings=(
                Finding("RULE-001", "WARN", ".", "Missing root\nline 100%"),
                Finding("SIZE-001", "FAIL", "a,b:c.py", "Too big"),
                Finding("HYGIENE-003", "INFO", ".agents/environment.json", "Optional"),
            ),
        )
        cmds = format_annotations(report)
        self.assertEqual(len(cmds), 2)
        self.assertEqual(cmds[0], "::warning title=RULE-001::Missing root%0Aline 100%25")
        self.assertEqual(cmds[1], "::error file=a%2Cb%3Ac.py,title=SIZE-001::Too big")

    def test_sticky_pr_comment_create_update_skip_and_403(self) -> None:
        err = io.StringIO()
        calls: list[tuple[str, str]] = []

        def fake_create(req: object, timeout: int = 15) -> _FakeHTTPResponse:
            calls.append((req.get_method(), req.full_url))  # type: ignore[attr-defined]
            return _FakeHTTPResponse([] if req.get_method() == "GET" else {"id": 10})  # type: ignore[attr-defined]

        with mock.patch("urllib.request.urlopen", side_effect=fake_create):
            status = upsert_pr_comment("https://api.github.com", "o/r", 7, "tok", "body", err)
        self.assertEqual(status, "created")
        self.assertEqual(calls[0][0], "GET")
        self.assertEqual(calls[1][0], "POST")

        calls.clear()

        def fake_update(req: object, timeout: int = 15) -> _FakeHTTPResponse:
            calls.append((req.get_method(), req.full_url))  # type: ignore[attr-defined]
            if req.get_method() == "GET":  # type: ignore[attr-defined]
                return _FakeHTTPResponse([{"id": 42, "body": f"{COMMENT_MARKER}\nold"}])
            return _FakeHTTPResponse({"id": 42})

        with mock.patch("urllib.request.urlopen", side_effect=fake_update):
            status = upsert_pr_comment("https://api.github.com", "o/r", 7, "tok", "new", err)
        self.assertEqual(status, "updated")
        self.assertEqual(calls[1], ("PATCH", "https://api.github.com/repos/o/r/issues/comments/42"))

        forbidden = urllib.error.HTTPError("https://api.github.com", 403, "Forbidden", {}, None)  # type: ignore[arg-type]
        with mock.patch("urllib.request.urlopen", side_effect=forbidden):
            status = upsert_pr_comment("https://api.github.com", "o/r", 7, "tok", "new", err)
        self.assertEqual(status, "skipped_forbidden")
        self.assertIn("403", err.getvalue())

        # Non-PR event skips cleanly inside run_action without calling urlopen.
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp) / "event.json"
            ev.write_text('{"ref": "refs/heads/main"}', encoding="utf-8")
            self.assertIsNone(detect_pr_number(str(ev)))
            out_buf, err_buf = io.StringIO(), io.StringIO()
            rc = run_action(
                env={
                    "AUDIT_PATH": str(FIXTURES / "passing_repo"),
                    "AUDIT_COMMENT_PR": "true",
                    "GITHUB_EVENT_PATH": str(ev),
                    "GITHUB_REPOSITORY": "o/r",
                    "GITHUB_TOKEN": "tok",
                },
                stdout=out_buf,
                stderr=err_buf,
            )
            self.assertEqual(rc, 0)
            self.assertIn("skipping non-PR event", out_buf.getvalue())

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
