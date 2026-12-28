"""Unit tests for config loading, suppression flags, quiet mode, and nested .gitignore."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from antigravity_audit.checks import run_audit  # noqa: E402
from antigravity_audit.cli import main  # noqa: E402
from antigravity_audit.config import ConfigError, is_check_disabled, resolve_config  # noqa: E402
from antigravity_audit.scanner import scan_repository  # noqa: E402


class TestConfigAndSuppression(unittest.TestCase):
    """Verify .antigravity-audit.json validation, merging, --disable, and --quiet."""

    def _write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_auto_config_and_cli_merge_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(
                root,
                ".antigravity-audit.json",
                json.dumps({
                    "max_lines": 500,
                    "max_bytes": 20_000,
                    "strict": True,
                    "quiet": False,
                    "ignore": ["generated/**"],
                    "disable": ["hygiene-002"],
                }),
            )
            cfg = resolve_config(
                root,
                max_lines=900,
                ignore=["docs/*.tmp", "generated/**"],
                disable=["RULE-002"],
                quiet=True,
            )
            self.assertEqual(cfg.max_lines, 900)
            self.assertEqual(cfg.max_bytes, 20_000)
            self.assertTrue(cfg.strict)
            self.assertTrue(cfg.quiet)
            self.assertEqual(cfg.ignore_patterns, ("generated/**", "docs/*.tmp"))
            self.assertEqual(cfg.disabled_checks, ("HYGIENE-002", "RULE-002"))

    def test_config_validation_errors_and_cli_exit_2(self) -> None:
        cases = [
            ("bad_json", "{not json"),
            ("non_object", '["a"]'),
            ("unknown_key", '{"bogus": true}'),
            ("bool_max_lines", '{"max_lines": true}'),
            ("zero_max_bytes", '{"max_bytes": 0}'),
            ("bad_strict", '{"strict": "yes"}'),
            ("bad_ignore", '{"ignore": ["ok", ""]}'),
        ]
        for label, payload in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                cfg_file = self._write(root, "custom.json", payload)
                with self.assertRaises(ConfigError):
                    resolve_config(root, config_path=cfg_file)
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = main([str(root), "--config", str(cfg_file)])
                self.assertEqual(rc, 2)
                self.assertIn("Error:", err.getvalue())

    def test_disable_exact_and_prefix_and_quiet_across_formats(self) -> None:
        self.assertTrue(is_check_disabled("HYGIENE-003", ["HYGIENE-003"]))
        self.assertTrue(is_check_disabled("HYGIENE-003", ["hygiene"]))
        self.assertFalse(is_check_disabled("HYGIENE-003", ["HYGIENE-002"]))
        self.assertFalse(is_check_disabled("RULE-001", ["RULE-00"]))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "AGENTS.md", "No verification command here.\n")
            self._write(root, "nested/CLAUDE.md", "# Nested\n")

            base = run_audit(root)
            ids = {f.check_id for f in base.findings}
            self.assertIn("HYGIENE-001", ids)
            self.assertIn("HYGIENE-002", ids)
            self.assertIn("RULE-002", ids)

            # Disable single ID and category prefix; confirm strict exit becomes 0.
            cfg = resolve_config(root, disable=["RULE-002", "HYGIENE"], strict=True)
            suppressed = run_audit(root, cfg)
            self.assertEqual(suppressed.findings, ())
            self.assertEqual(suppressed.exit_code(strict=True), 0)

            # --quiet hides INFO only across text, markdown, and json.
            for fmt in ("text", "markdown", "json"):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main([str(root), "--format", fmt, "--quiet"])
                self.assertEqual(rc, 0)
                rendered = buf.getvalue()
                self.assertNotIn("HYGIENE-002", rendered)
                self.assertNotIn("HYGIENE-003", rendered)
                self.assertIn("HYGIENE-001", rendered)
                if fmt == "json":
                    data = json.loads(rendered)
                    self.assertEqual(data["summary"]["info"], 0)
                    self.assertGreater(data["summary"]["warn"], 0)


class TestNestedGitignore(unittest.TestCase):
    """Verify directory-scoped nested .gitignore inheritance and negation."""

    def _write(self, root: Path, rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_nested_gitignore_scope_anchoring_and_negation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, ".gitignore", "*.bak\n")
            self._write(
                root,
                "app/.gitignore",
                "*.log\n!keep.log\n/only-here.txt\ngenerated/\n",
            )
            self._write(root, "app/debug.log", "ignored")
            self._write(root, "app/keep.log", "kept")
            self._write(root, "app/only-here.txt", "ignored")
            self._write(root, "app/sub/only-here.txt", "kept")
            self._write(root, "app/sub/deep.log", "ignored")
            self._write(root, "app/generated/out.js", "ignored")
            self._write(root, "app/old.bak", "ignored")
            self._write(root, "other/debug.log", "kept")
            self._write(root, "other/only-here.txt", "kept")
            self._write(root, "other/generated/keep.js", "kept")

            found = {item.rel_path for item in scan_repository(root)}
            self.assertIn("app/keep.log", found)
            self.assertIn("app/sub/only-here.txt", found)
            self.assertIn("other/debug.log", found)
            self.assertIn("other/only-here.txt", found)
            self.assertIn("other/generated/keep.js", found)
            for ignored in (
                "app/debug.log",
                "app/only-here.txt",
                "app/sub/deep.log",
                "app/generated/out.js",
                "app/old.bak",
            ):
                self.assertNotIn(ignored, found)

    def test_escaped_gitignore_markers_match_literal_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, ".gitignore", "\\#notes.txt\n\\!local.txt\n#comment.txt\n")
            self._write(root, "app/.gitignore", "/\\!*.log\n!/\\!keep.log\n")
            kept = {
                "#comment.txt",
                "app/!keep.log",
                "app/debug.log",
                "app/nested/!debug.log",
                "other/!debug.log",
            }
            for name in sorted(kept | {"#notes.txt", "!local.txt", "app/!debug.log"}):
                self._write(root, name, "fixture")

            found = {item.rel_path for item in scan_repository(root)}
            self.assertEqual(found, kept | {".gitignore", "app/.gitignore"})


if __name__ == "__main__":
    unittest.main()
