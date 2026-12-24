"""Core Antigravity readiness checks for rules, size, skills, and hygiene."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .frontmatter import parse_frontmatter
from .scanner import ScannedFile, glob_match, scan_repository

MAX_RULE_BYTES = 24_000
MAX_SKILL_LINES = 500
MAX_SKILL_BYTES = 24_000
MAX_SKILL_NAME_CHARS = 64
MAX_SKILL_DESC_CHARS = 1_024
MAX_BINARY_BYTES = 500_000
LARGE_LOCKFILE_BYTES = 46_080

VALID_TRIGGERS = frozenset({"always_on", "model_decision", "glob", "manual"})
CAMEL_TRIGGER_SUGGESTIONS = {
    "alwaysOn": "always_on",
    "modelDecision": "model_decision",
    "alwaysApply": "always_on",
}
_ROOT_RULE_NAMES = ("AGENTS.md", "GEMINI.md")
_NESTED_INSTRUCTION_NAMES = frozenset({"CLAUDE.md", "AGENTS.md", "GEMINI.md"})
_AGENTS_DIRS = (".agents", ".agent")

_VERIFY_CMD_RE = re.compile(
    r"\b(?:unittest|pytest|ruff|flake8|mypy|pyright|pylint|tox|nox|"
    r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|lint|build|typecheck|check)|"
    r"vitest|jest|eslint|tsc|biome|go\s+(?:test|vet|build)|"
    r"cargo\s+(?:test|check|clippy|build)|mvn\b|gradle\b|"
    r"make\s+(?:test|check|lint|build)|ctest|dotnet\s+(?:test|build)|rspec|mix\s+test)\b",
    re.IGNORECASE,
)
_LOCKFILE_MENTION_RE = re.compile(
    r"lockfiles?|package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|bun\.lockb?",
    re.IGNORECASE,
)
_EXCLUSION_WORD_RE = re.compile(r"\b(?:ignore|exclude|skip|avoid|never|don't|do not|omit)\b", re.IGNORECASE)


@dataclass(frozen=True)
class AuditConfig:
    """Configurable thresholds and ignore patterns for an audit run."""

    max_lines: int = 800
    max_bytes: int = 46_080
    ignore_patterns: tuple[str, ...] = ()

    @property
    def warn_lines(self) -> int:
        return max(1, (self.max_lines * 3) // 4)

    @property
    def warn_bytes(self) -> int:
        return max(1, (self.max_bytes * 35) // 45)


@dataclass(frozen=True)
class Finding:
    """Single audit finding emitted by a check."""

    check_id: str
    severity: str
    path: str
    message: str


@dataclass(frozen=True)
class AuditReport:
    """Aggregated audit report for a repository root."""

    root: str
    files_scanned: int
    findings: tuple[Finding, ...]

    @property
    def fail_count(self) -> int:
        return sum(1 for item in self.findings if item.severity == "FAIL")

    @property
    def warn_count(self) -> int:
        return sum(1 for item in self.findings if item.severity == "WARN")

    @property
    def info_count(self) -> int:
        return sum(1 for item in self.findings if item.severity == "INFO")

    def exit_code(self, strict: bool = False) -> int:
        return 1 if self.fail_count > 0 or (strict and self.warn_count > 0) else 0


def _is_cli_ignored(rel_path: str, ignore_patterns: tuple[str, ...]) -> bool:
    return any(glob_match(rel_path, pat) for pat in ignore_patterns)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _load_registered_rules(
    root: Path, agents_dir: Path, rules_dir: Path, findings: list[Finding]
) -> set[Path]:
    """Load rule paths registered in ``rules.json`` as resolved ``Path`` objects."""
    rules_json = agents_dir / "rules.json"
    if not rules_json.is_file():
        return set()
    try:
        payload = json.loads(rules_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        rel_json = rules_json.relative_to(root).as_posix()
        findings.append(Finding("RULE-004", "FAIL", rel_json, f"Invalid JSON in rules.json: {exc}"))
        return set()
    entries: list[Any] = payload if isinstance(payload, list) else next(
        (payload[k] for k in ("rules", "files", "paths") if isinstance(payload, dict) and isinstance(payload.get(k), list)),
        [],
    )
    registered: set[Path] = set()
    for entry in entries:
        candidate = entry if isinstance(entry, str) else (
            (entry.get("path") or entry.get("file")) if isinstance(entry, dict) else None
        )
        if isinstance(candidate, str) and candidate.strip():
            for base in (root, agents_dir, rules_dir):
                registered.add((base / candidate.strip()).resolve())
    return registered


def _has_nonempty_globs(data: dict[str, Any]) -> bool:
    for key in ("globs", "glob"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return True
        if isinstance(val, list) and any(isinstance(i, str) and i.strip() for i in val):
            return True
    return False


def _validate_rule_file(root: Path, md_file: Path, findings: list[Finding]) -> None:
    rel = md_file.relative_to(root).as_posix()
    try:
        size_bytes = md_file.stat().st_size
    except OSError:
        return
    if size_bytes > MAX_RULE_BYTES:
        findings.append(Finding("RULE-007", "FAIL", rel, f"Rule file is {size_bytes} bytes (max {MAX_RULE_BYTES})."))
    fm = parse_frontmatter(_read_text(md_file))
    if not fm.has_frontmatter or fm.error:
        msg = f"Invalid YAML frontmatter: {fm.error}" if fm.error else "Missing leading YAML frontmatter (--- ... ---)."
        findings.append(Finding("RULE-005", "FAIL", rel, msg))
        return
    if "trigger" not in fm.data:
        camel = next((k for k in fm.data if k in CAMEL_TRIGGER_SUGGESTIONS), None)
        msg = (
            f"Found camelCase key '{camel}'; use 'trigger: {CAMEL_TRIGGER_SUGGESTIONS[camel]}'."
            if camel else "Missing required snake_case 'trigger' key in frontmatter."
        )
        findings.append(Finding("RULE-005", "FAIL", rel, msg))
        return
    trigger = fm.data["trigger"]
    if isinstance(trigger, str) and trigger in CAMEL_TRIGGER_SUGGESTIONS:
        findings.append(Finding("RULE-005", "FAIL", rel, f"Invalid camelCase trigger '{trigger}'; use '{CAMEL_TRIGGER_SUGGESTIONS[trigger]}'."))
        return
    if not isinstance(trigger, str) or trigger not in VALID_TRIGGERS:
        note = " (use snake_case)" if isinstance(trigger, str) and any(c.isupper() for c in trigger) else ""
        findings.append(Finding("RULE-005", "FAIL", rel, f"Invalid trigger {trigger!r}{note}; expected {sorted(VALID_TRIGGERS)}."))
        return
    if trigger == "glob" and not _has_nonempty_globs(fm.data):
        findings.append(Finding("RULE-006", "FAIL", rel, "Rule with 'trigger: glob' must define 'globs' (or 'glob')."))
    if trigger == "model_decision" and (not isinstance(fm.data.get("description"), str) or not fm.data["description"].strip()):
        findings.append(Finding("RULE-006", "FAIL", rel, "Rule with 'trigger: model_decision' must define 'description'."))


def _check_rules(root: Path, scanned: list[ScannedFile], config: AuditConfig, findings: list[Finding]) -> str:
    root_texts: list[str] = []
    for name in _ROOT_RULE_NAMES:
        candidate = root / name
        if candidate.is_file():
            size_bytes = candidate.stat().st_size
            root_texts.append(_read_text(candidate))
            if size_bytes > MAX_RULE_BYTES:
                findings.append(Finding("RULE-001", "FAIL", name, f"{name} is {size_bytes} bytes (max {MAX_RULE_BYTES})."))
    if not root_texts:
        findings.append(Finding("RULE-001", "WARN", ".", "Missing root AGENTS.md or GEMINI.md."))
    for item in scanned:
        if item.path.name in _NESTED_INSTRUCTION_NAMES and "/" in item.rel_path:
            findings.append(Finding("RULE-002", "WARN", item.rel_path, f"Nested {item.path.name} is ignored when opened at repository root."))
    for dir_name in _AGENTS_DIRS:
        agents_dir, rules_dir = root / dir_name, root / dir_name / "rules"
        if not rules_dir.is_dir():
            continue
        md_files = [p for p in sorted(rules_dir.rglob("*.md")) if p.is_file() and not _is_cli_ignored(p.relative_to(root).as_posix(), config.ignore_patterns)]
        if dir_name == ".agent" and md_files:
            findings.append(Finding("RULE-003", "INFO", ".agent/rules", "Legacy .agent/rules/ detected; migrate to .agents/rules/."))
        registered = _load_registered_rules(root, agents_dir, rules_dir, findings)
        for md_file in md_files:
            if md_file.parent != rules_dir and md_file.resolve() not in registered:
                findings.append(Finding("RULE-004", "FAIL", md_file.relative_to(root).as_posix(), f"Nested rule is not registered in {dir_name}/rules.json."))
            _validate_rule_file(root, md_file, findings)
    return "\n".join(root_texts)


def _check_efficiency(
    scanned: list[ScannedFile], config: AuditConfig, root_rules_text: str, findings: list[Finding]
) -> None:
    mentions_exclusion = bool(
        root_rules_text and _LOCKFILE_MENTION_RE.search(root_rules_text) and _EXCLUSION_WORD_RE.search(root_rules_text)
    )
    for item in scanned:
        if item.is_lockfile:
            if item.size_bytes > LARGE_LOCKFILE_BYTES:
                sev = "INFO" if mentions_exclusion else "WARN"
                tail = "exclusion noted in root rules." if mentions_exclusion else f"document excluding {item.path.name} in AGENTS.md."
                findings.append(Finding("LOCK-001", sev, item.rel_path, f"Large lockfile ({item.size_bytes} bytes); {tail}"))
            continue
        if item.is_binary:
            if item.size_bytes > MAX_BINARY_BYTES:
                findings.append(Finding("BIN-001", "WARN", item.rel_path, f"Large binary file ({item.size_bytes} bytes; max {MAX_BINARY_BYTES})."))
            continue
        lines = len(_read_text(item.path).splitlines())
        if lines > config.max_lines or item.size_bytes > config.max_bytes:
            findings.append(Finding("SIZE-001", "FAIL", item.rel_path, f"Exceeds read ceiling ({lines} lines, {item.size_bytes} bytes; max {config.max_lines}/{config.max_bytes})."))
        elif lines > config.warn_lines or item.size_bytes > config.warn_bytes:
            findings.append(Finding("SIZE-001", "WARN", item.rel_path, f"Approaching read ceiling ({lines} lines, {item.size_bytes} bytes; warn {config.warn_lines}/{config.warn_bytes})."))


def _check_skills(root: Path, config: AuditConfig, findings: list[Finding]) -> None:
    for dir_name in _AGENTS_DIRS:
        skills_dir = root / dir_name / "skills"
        if skills_dir.is_dir():
            for child in sorted(skills_dir.iterdir()):
                rel_dir = child.relative_to(root).as_posix()
                if not child.is_dir() or child.name.startswith(".") or _is_cli_ignored(rel_dir, config.ignore_patterns):
                    continue
                skill_md = child / "SKILL.md"
                if not skill_md.is_file():
                    findings.append(Finding("SKILL-001", "FAIL", rel_dir, "Skill directory is missing SKILL.md."))
                    continue
                rel_md = skill_md.relative_to(root).as_posix()
                if _is_cli_ignored(rel_md, config.ignore_patterns):
                    continue
                text, size_bytes = _read_text(skill_md), skill_md.stat().st_size
                lines = len(text.splitlines())
                if lines > MAX_SKILL_LINES or size_bytes > MAX_SKILL_BYTES:
                    findings.append(Finding("SKILL-003", "WARN", rel_md, f"SKILL.md is large ({lines} lines, {size_bytes} bytes; warn {MAX_SKILL_LINES}/{MAX_SKILL_BYTES})."))
                fm = parse_frontmatter(text)
                if not fm.has_frontmatter or fm.error:
                    findings.append(Finding("SKILL-002", "FAIL", rel_md, fm.error or "Missing YAML frontmatter in SKILL.md."))
                    continue
                name, desc = fm.data.get("name"), fm.data.get("description")
                if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_SKILL_NAME_CHARS:
                    findings.append(Finding("SKILL-002", "FAIL", rel_md, f"SKILL.md 'name' must be non-empty and <= {MAX_SKILL_NAME_CHARS} chars."))
                if not isinstance(desc, str) or not desc.strip() or len(desc.strip()) > MAX_SKILL_DESC_CHARS:
                    findings.append(Finding("SKILL-002", "FAIL", rel_md, f"SKILL.md 'description' must be non-empty and <= {MAX_SKILL_DESC_CHARS} chars."))
        wf_dir = root / dir_name / "workflows"
        if wf_dir.is_dir():
            for wf in sorted(wf_dir.glob("*.md")):
                rel_wf = wf.relative_to(root).as_posix()
                if not _is_cli_ignored(rel_wf, config.ignore_patterns):
                    findings.append(Finding("SKILL-004", "WARN", rel_wf, f"Legacy workflow; migrate to .agents/skills/{wf.stem}/SKILL.md."))


def _check_hygiene(root: Path, root_rules_text: str, findings: list[Finding]) -> None:
    if root_rules_text and not _VERIFY_CMD_RE.search(root_rules_text):
        findings.append(Finding("HYGIENE-001", "WARN", "AGENTS.md", "Document at least one local test, lint, typecheck, or build command."))
    wf_dir = root / ".github" / "workflows"
    if not (wf_dir.is_dir() and any(p.is_file() for pat in ("*.yml", "*.yaml") for p in wf_dir.glob(pat))):
        findings.append(Finding("HYGIENE-002", "INFO", ".github/workflows", "No CI workflow files found under .github/workflows/."))
    env_file = root / ".agents" / "environment.json"
    if not env_file.is_file():
        findings.append(Finding("HYGIENE-003", "INFO", ".agents/environment.json", "No .agents/environment.json found (optional for Remote Agents)."))
        return
    try:
        json.loads(env_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        findings.append(Finding("HYGIENE-003", "FAIL", ".agents/environment.json", f"Invalid JSON: {exc}"))


def run_audit(root: Path, config: AuditConfig | None = None) -> AuditReport:
    """Run all Phase 1 Antigravity repository checks against ``root``."""
    resolved = root.resolve()
    cfg = config or AuditConfig()
    scanned = scan_repository(resolved, cfg.ignore_patterns)
    findings: list[Finding] = []
    root_rules_text = _check_rules(resolved, scanned, cfg, findings)
    _check_efficiency(scanned, cfg, root_rules_text, findings)
    _check_skills(resolved, cfg, findings)
    _check_hygiene(resolved, root_rules_text, findings)
    return AuditReport(root=str(resolved), files_scanned=len(scanned), findings=tuple(findings))
