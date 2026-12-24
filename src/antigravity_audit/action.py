"""GitHub Actions composite runner with annotations and sticky PR comments."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping, TextIO

from .checks import AuditReport, run_audit
from .config import ConfigError, resolve_config
from .formatters import format_report

COMMENT_MARKER = "<!-- antigravity-repo-audit -->"
_API_HEADERS = {
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "antigravity-repo-audit",
}


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_prop(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def format_annotations(report: AuditReport) -> list[str]:
    """Build GitHub Actions workflow commands for FAIL and WARN findings."""
    commands: list[str] = []
    for finding in report.findings:
        if finding.severity == "FAIL":
            level = "error"
        elif finding.severity == "WARN":
            level = "warning"
        else:
            continue
        props: list[str] = []
        if finding.path and finding.path != ".":
            props.append(f"file={_escape_prop(finding.path)}")
        props.append(f"title={_escape_prop(finding.check_id)}")
        commands.append(f"::{level} {','.join(props)}::{_escape_data(finding.message)}")
    return commands


def detect_pr_number(event_path: str | None) -> int | None:
    """Return the pull request number from ``GITHUB_EVENT_PATH`` if present."""
    if not event_path:
        return None
    try:
        payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or "pull_request" not in payload:
        return None
    pr = payload.get("pull_request")
    num = pr.get("number") if isinstance(pr, dict) else payload.get("number")
    if isinstance(num, bool) or not isinstance(num, int):
        return None
    return num


def _api_request(method: str, url: str, token: str, body: dict[str, Any] | None = None) -> Any:
    headers = dict(_API_HEADERS)
    headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else None


def upsert_pr_comment(
    api_url: str, repo: str, pr_number: int, token: str, markdown_body: str, stderr: TextIO
) -> str:
    """Create or update a sticky PR comment marked with ``COMMENT_MARKER``."""
    base = f"{api_url.rstrip('/')}/repos/{repo}/issues/{pr_number}/comments"
    marked_body = f"{COMMENT_MARKER}\n{markdown_body}\n"
    try:
        comments = _api_request("GET", f"{base}?per_page=100", token)
        existing_id: int | None = None
        if isinstance(comments, list):
            for item in comments:
                if isinstance(item, dict) and COMMENT_MARKER in str(item.get("body", "")):
                    cid = item.get("id")
                    if isinstance(cid, int) and not isinstance(cid, bool):
                        existing_id = cid
                        break
        if existing_id is not None:
            patch_url = f"{api_url.rstrip('/')}/repos/{repo}/issues/comments/{existing_id}"
            _api_request("PATCH", patch_url, token, {"body": marked_body})
            return "updated"
        _api_request("POST", base, token, {"body": marked_body})
        return "created"
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            print(
                f"Warning: skipped PR comment (HTTP 403; likely fork PR or missing pull-requests: write).",
                file=stderr,
            )
            return "skipped_forbidden"
        print(f"Warning: failed to post PR comment (HTTP {exc.code}).", file=stderr)
        return "error"
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        print(f"Warning: failed to post PR comment: {exc}", file=stderr)
        return "error"


def _write_outputs(gh_out: str | None, rc: int, fail: int = 0, warn: int = 0, info: int = 0) -> None:
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"exit-code={rc}\nfail-count={fail}\nwarn-count={warn}\ninfo-count={info}\n")


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("true", "1", "yes")


def _parse_opt_bool(raw: str | None) -> bool | None:
    if raw is None or raw.strip() == "":
        return None
    return raw.strip().lower() in ("true", "1", "yes")


def _parse_opt_int(raw: str | None, label: str) -> int | None:
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"Invalid integer for {label}: {raw!r}") from exc


def _parse_lines(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(line.strip() for line in raw.splitlines() if line.strip())


def run_action(
    env: Mapping[str, str] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Execute the composite GitHub Action using environment variables."""
    environ = os.environ if env is None else env
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    gh_out = environ.get("GITHUB_OUTPUT")

    fmt = environ.get("AUDIT_FORMAT", "markdown").strip() or "markdown"
    if fmt not in ("text", "markdown", "json"):
        print(f"Error: unsupported format {fmt!r}; expected text, markdown, or json.", file=err)
        _write_outputs(gh_out, 2)
        return 2

    target = Path(environ.get("AUDIT_PATH", ".").strip() or ".")
    if not target.is_dir():
        print(f"Error: path is not an existing directory: {target}", file=err)
        _write_outputs(gh_out, 2)
        return 2

    cfg_raw = environ.get("AUDIT_CONFIG", "").strip()
    try:
        config = resolve_config(
            target,
            config_path=Path(cfg_raw) if cfg_raw else None,
            max_lines=_parse_opt_int(environ.get("AUDIT_MAX_LINES"), "max-lines"),
            max_bytes=_parse_opt_int(environ.get("AUDIT_MAX_BYTES"), "max-bytes"),
            ignore=_parse_lines(environ.get("AUDIT_IGNORE")),
            disable=_parse_lines(environ.get("AUDIT_DISABLE")),
            strict=_parse_opt_bool(environ.get("AUDIT_STRICT")),
            quiet=_parse_opt_bool(environ.get("AUDIT_QUIET")),
        )
    except ConfigError as exc:
        print(f"Error: {exc}", file=err)
        _write_outputs(gh_out, 2)
        return 2

    report = run_audit(target, config)
    print(format_report(report, fmt, strict=config.strict), file=out)
    if _parse_bool(environ.get("AUDIT_ANNOTATE"), True):
        for cmd in format_annotations(report):
            print(cmd, file=out)

    markdown = format_report(report, "markdown", strict=config.strict)
    gh_summary = environ.get("GITHUB_STEP_SUMMARY")
    if _parse_bool(environ.get("AUDIT_WRITE_SUMMARY"), True) and gh_summary:
        with open(gh_summary, "a", encoding="utf-8") as fh:
            fh.write(markdown + "\n")

    if _parse_bool(environ.get("AUDIT_COMMENT_PR"), False):
        pr_number = detect_pr_number(environ.get("GITHUB_EVENT_PATH"))
        repo = environ.get("GITHUB_REPOSITORY", "").strip()
        token = environ.get("GITHUB_TOKEN", "").strip()
        api_url = environ.get("GITHUB_API_URL", "https://api.github.com").strip()
        if pr_number is None:
            print("Notice: comment-pr enabled, skipping non-PR event.", file=out)
        elif not repo or not token:
            print("Warning: skipped PR comment (missing GITHUB_REPOSITORY or GITHUB_TOKEN).", file=err)
        else:
            upsert_pr_comment(api_url, repo, pr_number, token, markdown, err)

    exit_code = report.exit_code(strict=config.strict)
    _write_outputs(gh_out, exit_code, report.fail_count, report.warn_count, report.info_count)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(run_action())
