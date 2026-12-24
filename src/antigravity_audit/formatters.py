"""Terminal text, GitHub Markdown, and JSON renderers for audit reports."""

from __future__ import annotations

import json
from typing import Any

from .checks import AuditReport

_HEADERS = ("SEVERITY", "CHECK", "PATH", "MESSAGE")


def _escape_md(value: str) -> str:
    """Escape Markdown table delimiters and collapse line breaks."""
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def format_text(report: AuditReport, strict: bool = False) -> str:
    """Render an aligned plain-text audit table for terminal output."""
    status = "PASS" if report.exit_code(strict=strict) == 0 else "FAIL"
    lines = [f"Antigravity Repo Audit: {report.root}"]
    if report.findings:
        rows = [(f.severity, f.check_id, f.path, f.message) for f in report.findings]
        widths = [
            max(len(_HEADERS[idx]), *(len(row[idx]) for row in rows))
            for idx in range(3)
        ]
        header_line = (
            f"{_HEADERS[0]:<{widths[0]}}  {_HEADERS[1]:<{widths[1]}}  "
            f"{_HEADERS[2]:<{widths[2]}}  {_HEADERS[3]}"
        )
        sep_line = (
            f"{'-' * widths[0]}  {'-' * widths[1]}  "
            f"{'-' * widths[2]}  {'-' * len(_HEADERS[3])}"
        )
        lines.extend(["", header_line, sep_line])
        for sev, cid, path, msg in rows:
            lines.append(f"{sev:<{widths[0]}}  {cid:<{widths[1]}}  {path:<{widths[2]}}  {msg}")
    else:
        lines.extend(["", "No findings."])
    lines.extend(
        [
            "",
            (
                f"Files scanned: {report.files_scanned} | "
                f"FAIL: {report.fail_count} | WARN: {report.warn_count} | "
                f"INFO: {report.info_count} | Status: {status}"
                + (" (strict)" if strict else "")
            ),
        ]
    )
    return "\n".join(lines)


def format_markdown(report: AuditReport, strict: bool = False) -> str:
    """Render a GitHub-flavored Markdown summary suitable for PR comments."""
    status = "PASS" if report.exit_code(strict=strict) == 0 else "FAIL"
    mode = " (strict)" if strict else ""
    lines = [
        "## Antigravity Repo Audit",
        "",
        (
            f"**Status:** `{status}`{mode} | **Files scanned:** `{report.files_scanned}` | "
            f"**FAIL:** `{report.fail_count}` | **WARN:** `{report.warn_count}` | "
            f"**INFO:** `{report.info_count}`"
        ),
        "",
    ]
    if report.findings:
        lines.append("| Severity | Check | Path | Message |")
        lines.append("| --- | --- | --- | --- |")
        for finding in report.findings:
            lines.append(
                f"| `{_escape_md(finding.severity)}` | `{_escape_md(finding.check_id)}` | "
                f"`{_escape_md(finding.path)}` | {_escape_md(finding.message)} |"
            )
    else:
        lines.append("No findings.")
    return "\n".join(lines)


def format_json(report: AuditReport, strict: bool = False) -> str:
    """Render a machine-readable JSON representation of ``report``."""
    payload: dict[str, Any] = {
        "root": report.root,
        "status": "pass" if report.exit_code(strict=strict) == 0 else "fail",
        "strict": strict,
        "files_scanned": report.files_scanned,
        "summary": {
            "fail": report.fail_count,
            "warn": report.warn_count,
            "info": report.info_count,
        },
        "findings": [
            {
                "check_id": finding.check_id,
                "severity": finding.severity,
                "path": finding.path,
                "message": finding.message,
            }
            for finding in report.findings
        ],
    }
    return json.dumps(payload, indent=2)


def format_report(report: AuditReport, fmt: str, strict: bool = False) -> str:
    """Dispatch report rendering for ``text``, ``markdown``, or ``json``."""
    if fmt == "text":
        return format_text(report, strict=strict)
    if fmt == "markdown":
        return format_markdown(report, strict=strict)
    if fmt == "json":
        return format_json(report, strict=strict)
    raise ValueError(f"Unsupported output format: {fmt!r}")
