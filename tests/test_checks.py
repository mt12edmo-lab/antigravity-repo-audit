"""Unit tests for repository checks, formatters, CLI, and stdlib constraint."""

from __future__ import annotations

import ast
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_audit.checks import AuditConfig, run_audit  # noqa: E402
from antigravity_audit.cli import main  # noqa: E402
from antigravity_audit.formatters import format_report  # noqa: E402

FIXTURES = REPO_ROOT / "tests" / "fixtures"


class TestFixtureRepos(unittest.TestCase):
    """Verify behavior on passing and intentionally failing mock repositories."""

    def test_passing_repo_clean_and_all_formats(self) -> None:
        report = run_audit(FIXTURES / "passing_repo")
        self.assertEqual(report.fail_count, 0)
        self.assertEqual(report.warn_count, 0)
        self.assertEqual(report.info_count, 0)
        self.assertEqual(report.exit_code(strict=True), 0)

        text_out = format_report(report, "text", strict=True)
        self.assertIn("No findings.", text_out)
        self.assertIn("Status: PASS (strict)", text_out)

        md_out = format_report(report, "markdown", strict=True)
        self.assertIn("**Status:** `PASS` (strict)", md_out)

        payload = json.loads(format_report(report, "json", strict=True))
        self.assertEqual(payload["status"], "pass")
        self.assertEqual(payload["findings"], [])

    def test_failing_repo_flags_expected_issues(self) -> None:
        report = run_audit(FIXTURES / "failing_repo")
        self.assertEqual(report.exit_code(strict=False), 1)
        by_id: dict[str, list[tuple[str, str, str]]] = {}
        for item in report.findings:
            by_id.setdefault(item.check_id, []).append((item.severity, item.path, item.message))

        self.assertIn("HYGIENE-001", by_id)
        self.assertEqual(by_id["HYGIENE-001"][0][0], "WARN")
        self.assertIn("RULE-002", by_id)
        self.assertTrue(any(p == "nested/CLAUDE.md" for _, p, _ in by_id["RULE-002"]))
        self.assertIn("RULE-004", by_id)
        self.assertTrue(any(p.endswith("nested/hidden.md") for _, p, _ in by_id["RULE-004"]))
        self.assertIn("RULE-005", by_id)
        self.assertTrue(
            any("camelCase" in msg and "always_on" in msg for _, _, msg in by_id["RULE-005"])
        )
        self.assertIn("RULE-006", by_id)
        rule_006_paths = {p for _, p, _ in by_id["RULE-006"]}
        self.assertIn(".agents/rules/missing-glob.md", rule_006_paths)
        self.assertIn(".agents/rules/missing-desc.md", rule_006_paths)
        self.assertIn("SKILL-001", by_id)
        self.assertIn("SKILL-002", by_id)
        self.assertIn("SKILL-004", by_id)


class TestDynamicChecks(unittest.TestCase):
    """Verify edge cases using ephemeral temp repositories."""

    def _write(self, root: Path, rel: str, content: str | bytes) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def test_missing_and_oversized_root_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = run_audit(root)
            ids = {(f.check_id, f.severity) for f in report.findings}
            self.assertIn(("RULE-001", "WARN"), ids)
            self.assertEqual(report.exit_code(strict=False), 0)
            self.assertEqual(report.exit_code(strict=True), 1)

            self._write(root, "AGENTS.md", "python3 -m unittest\n" + ("x" * 24_100))
            report2 = run_audit(root)
            ids2 = {(f.check_id, f.severity) for f in report2.findings}
            self.assertIn(("RULE-001", "FAIL"), ids2)
            self.assertEqual(report2.exit_code(strict=False), 1)

    def test_oversized_rule_and_registered_nested_rule_and_legacy_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "Run `pytest`.\n")
            self._write(
                root,
                ".agents/rules.json",
                json.dumps({"rules": ["rules/sub/registered.md"]}),
            )
            self._write(
                root,
                ".agents/rules/sub/registered.md",
                "---\ntrigger: manual\n---\n" + ("a" * 24_100),
            )
            self._write(
                root,
                ".agent/rules/legacy.md",
                "---\nalwaysOn: true\n---\nLegacy camelCase key.\n",
            )
            report = run_audit(root)
            self.assertFalse(any(f.check_id == "RULE-004" for f in report.findings))
            self.assertTrue(any(f.check_id == "RULE-007" and f.severity == "FAIL" for f in report.findings))
            self.assertTrue(any(f.check_id == "RULE-003" and f.severity == "INFO" for f in report.findings))
            self.assertTrue(
                any(
                    f.check_id == "RULE-005" and "alwaysOn" in f.message and "always_on" in f.message
                    for f in report.findings
                )
            )

    def test_size_thresholds_overrides_and_ignore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "Run `python3 -m unittest`.\n")
            self._write(root, "warn.txt", "line\n" * 650)
            self._write(root, "fail_lines.txt", "line\n" * 850)
            self._write(root, "fail_bytes.txt", "a" * 47_000)

            report = run_audit(root)
            by_path = {f.path: f.severity for f in report.findings if f.check_id == "SIZE-001"}
            self.assertEqual(by_path.get("warn.txt"), "WARN")
            self.assertEqual(by_path.get("fail_lines.txt"), "FAIL")
            self.assertEqual(by_path.get("fail_bytes.txt"), "FAIL")

            cfg = AuditConfig(max_lines=1000, max_bytes=65_000, ignore_patterns=("fail_lines.txt",))
            relaxed = run_audit(root, cfg)
            self.assertFalse(any(f.check_id == "SIZE-001" for f in relaxed.findings))

    def test_binary_and_lockfile_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "Run `npm test`.\n")
            self._write(root, "asset.png", b"\x89PNG\r\n\x1a\n" + (b"\x00" * 510_000))
            self._write(root, "package-lock.json", "{}\n" + (" " * 47_000))

            report = run_audit(root)
            self.assertTrue(any(f.check_id == "BIN-001" and f.severity == "WARN" for f in report.findings))
            self.assertTrue(any(f.check_id == "LOCK-001" and f.severity == "WARN" for f in report.findings))
            self.assertFalse(any(f.check_id == "SIZE-001" and f.path == "package-lock.json" for f in report.findings))

            self._write(root, "AGENTS.md", "Run `npm test`. Skip lockfiles like package-lock.json.\n")
            report2 = run_audit(root)
            self.assertTrue(any(f.check_id == "LOCK-001" and f.severity == "INFO" for f in report2.findings))

    def test_skill_limits_and_info_strict_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "Run `pytest`.\n")
            long_desc = "d" * 1_030
            self._write(
                root,
                ".agents/skills/big/SKILL.md",
                f"---\nname: big\ndescription: {long_desc}\n---\n" + ("step\n" * 510),
            )
            report = run_audit(root)
            self.assertTrue(any(f.check_id == "SKILL-003" and f.severity == "WARN" for f in report.findings))
            self.assertTrue(any(f.check_id == "SKILL-002" and f.severity == "FAIL" for f in report.findings))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "Run `pytest`.\n")
            info_only = run_audit(root)
            self.assertEqual(info_only.fail_count, 0)
            self.assertEqual(info_only.warn_count, 0)
            self.assertGreater(info_only.info_count, 0)
            self.assertEqual(info_only.exit_code(strict=True), 0)

    def test_cli_json_and_invalid_path(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main([str(FIXTURES / "passing_repo"), "--format", "json", "--strict"])
        self.assertEqual(code, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["summary"]["fail"], 0)

        err_buf = io.StringIO()
        old_stderr = sys.stderr
        try:
            sys.stderr = err_buf
            bad_code = main([str(FIXTURES / "does-not-exist")])
        finally:
            sys.stderr = old_stderr
        self.assertEqual(bad_code, 2)


class TestStdlibOnly(unittest.TestCase):
    """Ensure all package imports belong solely to Python stdlib or itself."""

    def test_runtime_imports_are_stdlib_only(self) -> None:
        stdlib = sys.stdlib_module_names
        pkg_dir = SRC_DIR / "antigravity_audit"
        for py_file in sorted(pkg_dir.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib | {"antigravity_audit"}, f"{py_file.name}: {top}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib | {"antigravity_audit"}, f"{py_file.name}: {top}")


if __name__ == "__main__":
    unittest.main()
