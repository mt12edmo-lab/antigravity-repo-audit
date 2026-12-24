"""Command-line interface and exit-code handling for antigravity-repo-audit."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .checks import AuditConfig, run_audit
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
        "--strict",
        action="store_true",
        help="Exit non-zero on WARN findings in addition to FAIL findings.",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=800,
        help="Maximum line count before FAIL (default: 800).",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=46_080,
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
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_lines <= 0:
        print("Error: --max-lines must be a positive integer.", file=sys.stderr)
        return 2
    if args.max_bytes <= 0:
        print("Error: --max-bytes must be a positive integer.", file=sys.stderr)
        return 2

    target = Path(args.path)
    if not target.exists():
        print(f"Error: path does not exist: {target}", file=sys.stderr)
        return 2
    if not target.is_dir():
        print(f"Error: path is not a directory: {target}", file=sys.stderr)
        return 2

    config = AuditConfig(
        max_lines=args.max_lines,
        max_bytes=args.max_bytes,
        ignore_patterns=tuple(args.ignore),
    )
    report = run_audit(target, config)
    print(format_report(report, args.output_format, strict=args.strict))
    return report.exit_code(strict=args.strict)
