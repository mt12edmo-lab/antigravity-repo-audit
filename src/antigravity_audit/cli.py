"""Command-line interface and exit-code handling for antigravity-repo-audit."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .checks import run_audit
from .config import ConfigError, resolve_config
from .formatters import format_report


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="antigravity_audit",
        description=(
            "Audit a Git repository for Google Antigravity IDE, CLI, and "
            "Remote Agents readiness."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Repository directory to audit (default: current directory).",
    )
    parser.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        dest="output_format",
        help="Output format: text, markdown, or json (default: text).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to JSON config file (default: <path>/.antigravity-audit.json if present).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        default=None,
        help="Exit non-zero on WARN findings in addition to FAIL findings.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        default=None,
        help="Hide INFO findings from output.",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=None,
        help="Maximum line count before FAIL (default: 800).",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        help="Maximum byte size before FAIL (default: 46080).",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="GLOB",
        help="Additional glob pattern to exclude (repeatable).",
    )
    parser.add_argument(
        "--disable",
        action="append",
        default=[],
        metavar="CHECK",
        help="Disable check ID or category prefix, e.g. HYGIENE-003 or HYGIENE (repeatable).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    target = Path(args.path)
    if not target.exists():
        print(f"Error: path does not exist: {target}", file=sys.stderr)
        return 2
    if not target.is_dir():
        print(f"Error: path is not a directory: {target}", file=sys.stderr)
        return 2

    try:
        config = resolve_config(
            target,
            config_path=args.config,
            max_lines=args.max_lines,
            max_bytes=args.max_bytes,
            ignore=args.ignore,
            disable=args.disable,
            strict=args.strict,
            quiet=args.quiet,
        )
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    report = run_audit(target, config)
    print(format_report(report, args.output_format, strict=config.strict))
    return report.exit_code(strict=config.strict)
