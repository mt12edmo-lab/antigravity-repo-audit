"""Unit tests for the stdlib YAML frontmatter parser."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = str(Path(__file__).resolve().parents[1] / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from antigravity_audit.frontmatter import parse_frontmatter  # noqa: E402


class TestFrontmatterParser(unittest.TestCase):
    """Tests covering scalars, lists, block scalars, and error handling."""

    def test_missing_frontmatter(self) -> None:
        text = "# Heading\n\nBody text.\n"
        result = parse_frontmatter(text)
        self.assertFalse(result.has_frontmatter)
        self.assertIsNone(result.error)
        self.assertEqual(result.data, {})
        self.assertEqual(result.body, text)

    def test_unterminated_frontmatter(self) -> None:
        text = "---\ntrigger: always_on\n# no closing fence\n"
        result = parse_frontmatter(text)
        self.assertTrue(result.has_frontmatter)
        self.assertIsNotNone(result.error)
        self.assertIn("Unterminated", result.error or "")

    def test_empty_frontmatter(self) -> None:
        result = parse_frontmatter("---\n---\nHello\n")
        self.assertTrue(result.has_frontmatter)
        self.assertIsNone(result.error)
        self.assertEqual(result.data, {})
        self.assertEqual(result.body, "Hello\n")

    def test_scalars_quotes_comments_booleans_and_null(self) -> None:
        text = (
            "---\n"
            "trigger: always_on # inline comment\n"
            'title: "Quoted \\"value\\"\\nline"\n'
            "single: 'it''s valid'\n"
            "enabled: true\n"
            "disabled: false\n"
            "empty_null: null\n"
            "empty_tilde: ~\n"
            "bare_empty:\n"
            "---\n"
            "Body\n"
        )
        result = parse_frontmatter(text)
        self.assertIsNone(result.error)
        self.assertEqual(result.data["trigger"], "always_on")
        self.assertEqual(result.data["title"], 'Quoted "value"\nline')
        self.assertEqual(result.data["single"], "it's valid")
        self.assertIs(result.data["enabled"], True)
        self.assertIs(result.data["disabled"], False)
        self.assertIsNone(result.data["empty_null"])
        self.assertIsNone(result.data["empty_tilde"])
        self.assertIsNone(result.data["bare_empty"])
        self.assertEqual(
            result.raw_keys,
            ("trigger", "title", "single", "enabled", "disabled", "empty_null", "empty_tilde", "bare_empty"),
        )

    def test_flow_list_and_unclosed_flow_list(self) -> None:
        ok = parse_frontmatter('---\nglobs: ["**/*.py", tests/*.py]\n---\n')
        self.assertIsNone(ok.error)
        self.assertEqual(ok.data["globs"], ["**/*.py", "tests/*.py"])

        empty = parse_frontmatter("---\nglobs: []\n---\n")
        self.assertIsNone(empty.error)
        self.assertEqual(empty.data["globs"], [])

        bad = parse_frontmatter('---\nglobs: ["**/*.py"\n---\n')
        self.assertIsNotNone(bad.error)
        self.assertIn("flow list", bad.error or "")

    def test_block_list(self) -> None:
        text = (
            "---\n"
            "trigger: glob\n"
            "globs:\n"
            '  - "**/*.py"\n'
            "  - 'tests/*.py'\n"
            "  - src/*.py # trailing comment\n"
            "---\n"
            "Rule body.\n"
        )
        result = parse_frontmatter(text)
        self.assertIsNone(result.error)
        self.assertEqual(result.data["globs"], ["**/*.py", "tests/*.py", "src/*.py"])

    def test_block_scalars_folded_and_literal(self) -> None:
        text = (
            "---\n"
            "folded_clip: >\n"
            "  line one\n"
            "  line two\n"
            "folded_strip: >-\n"
            "  alpha\n"
            "  beta\n"
            "\n"
            "  gamma\n"
            "literal_clip: |\n"
            "  first\n"
            "  second\n"
            "literal_strip: |-\n"
            "  one\n"
            "  two\n"
            "---\n"
        )
        result = parse_frontmatter(text)
        self.assertIsNone(result.error)
        self.assertEqual(result.data["folded_clip"], "line one line two\n")
        self.assertEqual(result.data["folded_strip"], "alpha beta\n\ngamma")
        self.assertEqual(result.data["literal_clip"], "first\nsecond\n")
        self.assertEqual(result.data["literal_strip"], "one\ntwo")

    def test_bom_crlf_and_body_horizontal_rule(self) -> None:
        text = "\ufeff---\r\ntrigger: manual\r\n---\r\nIntro\r\n\r\n---\r\n\r\nAfter rule\r\n"
        result = parse_frontmatter(text)
        self.assertTrue(result.has_frontmatter)
        self.assertIsNone(result.error)
        self.assertEqual(result.data["trigger"], "manual")
        self.assertEqual(result.body, "Intro\n\n---\n\nAfter rule\n")

    def test_malformed_lines_return_error(self) -> None:
        no_colon = parse_frontmatter("---\nnot a mapping\n---\n")
        self.assertIsNotNone(no_colon.error)

        bad_key = parse_frontmatter("---\n123bad: value\n---\n")
        self.assertIsNotNone(bad_key.error)

        bad_indent = parse_frontmatter("---\n  orphan: value\n---\n")
        self.assertIsNotNone(bad_indent.error)

    def test_ellipsis_closing_delimiter(self) -> None:
        result = parse_frontmatter("---\ntrigger: manual\n...\nBody\n")
        self.assertTrue(result.has_frontmatter)
        self.assertIsNone(result.error)
        self.assertEqual(result.data["trigger"], "manual")
        self.assertEqual(result.body, "Body\n")


if __name__ == "__main__":
    unittest.main()
