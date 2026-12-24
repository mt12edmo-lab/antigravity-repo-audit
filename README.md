# antigravity-repo-audit

[![CI](https://github.com/mt12edmo-lab/antigravity-repo-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/mt12edmo-lab/antigravity-repo-audit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

Lightweight, zero-dependency Python 3.10+ CLI and composite GitHub Action that audits Git repositories for **Google Antigravity IDE, CLI, and Remote Agents** readiness.

Flags silent rule-loading failures, monoliths exceeding single-read ceilings, oversized binaries, undocumented lockfiles, invalid skill manifests, legacy workflows, and missing verification loops — using only the Python standard library, with nested `.gitignore` support for monorepos.

## Implemented Checks

| Check ID | Severity | What it checks |
| --- | --- | --- |
| `RULE-001` | `WARN` / `FAIL` | Root `AGENTS.md` or `GEMINI.md` exists (`WARN` if missing; `FAIL` if `> 24,000` bytes). |
| `RULE-002` | `WARN` | Flags nested `CLAUDE.md`, `AGENTS.md`, or `GEMINI.md` files ignored when opened at repo root. |
| `RULE-003` | `INFO` | Notes legacy `.agent/rules/` directory and recommends migrating to `.agents/rules/`. |
| `RULE-004` | `FAIL` | Flags nested `.agents/rules/**` `.md` files not registered in `.agents/rules.json` (or invalid JSON). |
| `RULE-005` | `FAIL` | Requires leading YAML frontmatter and valid snake_case `trigger` (`always_on`, `model_decision`, `glob`, `manual`); flags camelCase mistakes (`alwaysOn`, `modelDecision`, `alwaysApply`). |
| `RULE-006` | `FAIL` | Requires `globs` (or `glob`) for `trigger: glob`, and `description` for `trigger: model_decision`. |
| `RULE-007` | `FAIL` | Flags any rule file exceeding `24,000` bytes. |
| `SIZE-001` | `WARN` / `FAIL` | Flags text/source/doc files exceeding read ceilings (`WARN` `> 600` lines / `35 KiB`, `FAIL` `> 800` lines / `45 KiB` by default; configurable). |
| `BIN-001` | `WARN` | Flags committed binary/media files larger than `500 KB`. |
| `LOCK-001` | `INFO` / `WARN` | Detects lockfiles `> 45 KiB` (`package-lock.json`, `bun.lock`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`, etc.); `INFO` if root rules mention excluding lockfiles, else `WARN`. |
| `SKILL-001` | `FAIL` | Flags `.agents/skills/<name>/` directories missing `SKILL.md`. |
| `SKILL-002` | `FAIL` | Validates `SKILL.md` frontmatter has non-empty `name` (`<= 64` chars) and `description` (`<= 1,024` chars). |
| `SKILL-003` | `WARN` | Flags `SKILL.md` files exceeding `500` lines or `24,000` bytes. |
| `SKILL-004` | `WARN` | Flags legacy `.agents/workflows/*.md` files and recommends migration to `.agents/skills/<name>/SKILL.md`. |
| `HYGIENE-001` | `WARN` | Checks root `AGENTS.md`/`GEMINI.md` documents at least one local test, lint, typecheck, or build command. |
| `HYGIENE-002` | `INFO` | Checks for `.github/workflows/*.yml` or `*.yaml` CI files. |
| `HYGIENE-003` | `INFO` / `FAIL` | Checks for `.agents/environment.json` (`INFO` if absent; `FAIL` if malformed JSON). |

## Install & CLI Quick Start

Install with `pipx` or `pip` directly from GitHub:

```bash
pipx install "git+https://github.com/mt12edmo-lab/antigravity-repo-audit.git@v0.1.0"
# or
pip install "git+https://github.com/mt12edmo-lab/antigravity-repo-audit.git@v0.1.0"

antigravity-audit .
```

Or run directly from a checkout with no install required:

```bash
PYTHONPATH=src python3 -m antigravity_audit . --format markdown --strict
```

### Flags

| Flag | Default | Description |
| --- | --- | --- |
| `path` | `.` | Repository directory to audit. |
| `--format text\|markdown\|json` | `text` | Output format for terminal, PR comments/job summaries, or tooling. |
| `--config <path>` | auto | Path to JSON config file (defaults to `<path>/.antigravity-audit.json` if present). |
| `--strict` | `false` | Exit non-zero on `WARN` findings in addition to `FAIL`. |
| `-q`, `--quiet` | `false` | Hide `INFO` findings from output. |
| `--max-lines <int>` | `800` | Maximum line count before `FAIL` (`WARN` scales to 75%). |
| `--max-bytes <int>` | `46080` | Maximum byte size before `FAIL` (`WARN` scales to 35/45). |
| `--ignore <glob>` | *(none)* | Repeatable custom glob exclusion pattern. |
| `--disable <check>` | *(none)* | Repeatable check ID or category prefix (e.g., `HYGIENE-003` or `HYGIENE`). |
| `--version` | — | Print installed version and exit. |

### Exit Codes

- `0` — Pass (no `FAIL`, and no `WARN` when `--strict` is set; `INFO` never fails).
- `1` — Audit failure (`FAIL` findings, or `WARN` findings under `--strict`).
- `2` — Invalid CLI invocation or malformed `.antigravity-audit.json` configuration.

## Configuration (`.antigravity-audit.json`)

Place an optional `.antigravity-audit.json` at the target repository root (or pass `--config`):

```json
{
  "max_lines": 800,
  "max_bytes": 46080,
  "strict": false,
  "quiet": false,
  "ignore": ["docs/generated/**", "*.snap"],
  "disable": ["HYGIENE-003"]
}
```

- **Precedence:** Explicit CLI flags override scalar values (`max_lines`, `max_bytes`, `strict`, `quiet`). List fields (`ignore`, `disable`) are unioned with CLI flags.
- **Validation:** Unknown keys, non-positive thresholds (including booleans), or invalid types exit with status `2`.
- **Nested `.gitignore`:** Subdirectory `.gitignore` files are inherited and scoped per directory, supporting leading `/` anchoring, trailing `/` directory rules, and `!` negation.

## Sample Output

### Terminal (`--format text`)

```text
Antigravity Repo Audit: .../tests/fixtures/failing_repo

SEVERITY  CHECK        PATH                               MESSAGE
--------  -----------  ---------------------------------  -------
WARN      RULE-002     nested/CLAUDE.md                   Nested CLAUDE.md is ignored when opened at repository root.
FAIL      RULE-005     .agents/rules/camel-trigger.md     Invalid camelCase trigger 'alwaysOn'; use 'always_on'.
FAIL      RULE-006     .agents/rules/missing-desc.md      Rule with 'trigger: model_decision' must define 'description'.
FAIL      RULE-006     .agents/rules/missing-glob.md      Rule with 'trigger: glob' must define 'globs' (or 'glob').
FAIL      RULE-004     .agents/rules/nested/hidden.md     Nested rule is not registered in .agents/rules.json.
FAIL      RULE-005     .agents/rules/no-frontmatter.md    Missing leading YAML frontmatter (--- ... ---).
FAIL      SKILL-002    .agents/skills/bad-skill/SKILL.md  SKILL.md 'name' must be non-empty and <= 64 chars.
FAIL      SKILL-002    .agents/skills/bad-skill/SKILL.md  SKILL.md 'description' must be non-empty and <= 1024 chars.
FAIL      SKILL-001    .agents/skills/empty-skill         Skill directory is missing SKILL.md.
WARN      SKILL-004    .agents/workflows/legacy.md        Legacy workflow; migrate to .agents/skills/legacy/SKILL.md.
WARN      HYGIENE-001  AGENTS.md                          Document at least one local test, lint, typecheck, or build command.
INFO      HYGIENE-002  .github/workflows                  No CI workflow files found under .github/workflows/.
INFO      HYGIENE-003  .agents/environment.json           No .agents/environment.json found (optional for Remote Agents).

Files scanned: 10 | FAIL: 8 | WARN: 3 | INFO: 2 | Status: FAIL
```

### Markdown (`--format markdown`)

```markdown
## Antigravity Repo Audit

**Status:** `FAIL` | **Files scanned:** `10` | **FAIL:** `8` | **WARN:** `3` | **INFO:** `2`

| Severity | Check | Path | Message |
| --- | --- | --- | --- |
| `WARN` | `RULE-002` | `nested/CLAUDE.md` | Nested CLAUDE.md is ignored when opened at repository root. |
| `FAIL` | `RULE-005` | `.agents/rules/camel-trigger.md` | Invalid camelCase trigger 'alwaysOn'; use 'always_on'. |
| `FAIL` | `RULE-006` | `.agents/rules/missing-desc.md` | Rule with 'trigger: model_decision' must define 'description'. |
| `FAIL` | `SKILL-001` | `.agents/skills/empty-skill` | Skill directory is missing SKILL.md. |
| `INFO` | `HYGIENE-003` | `.agents/environment.json` | No .agents/environment.json found (optional for Remote Agents). |
```

## GitHub Action Usage

Pin to the floating `@v0` major tag (inline `::error` / `::warning` PR annotations require zero extra permissions; set `comment-pr: "true"` and grant `pull-requests: write` to upsert a single sticky PR comment):

```yaml
name: Antigravity Audit

on: [pull_request]

permissions:
  contents: read
  # Uncomment if comment-pr is enabled:
  # pull-requests: write

jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: mt12edmo-lab/antigravity-repo-audit@v0
        with:
          path: "."
          format: "markdown"
          annotate: "true"
          write-summary: "true"
          # comment-pr: "true"
          # disable: |
          #   HYGIENE-003
```

### Action Inputs

| Input | Default | Description |
| --- | --- | --- |
| `path` | `"."` | Repository directory to audit. |
| `format` | `"markdown"` | Report format printed to stdout (`text`, `markdown`, `json`). |
| `config` | `""` | Optional path to JSON config file (defaults to `<path>/.antigravity-audit.json` if present). |
| `strict` | `""` | Fail on `WARN` findings (`true`/`false`; empty inherits config or `false`). |
| `quiet` | `""` | Hide `INFO` findings (`true`/`false`; empty inherits config or `false`). |
| `max-lines` | `""` | Maximum line count before `FAIL` (empty inherits config or `800`). |
| `max-bytes` | `""` | Maximum byte size before `FAIL` (empty inherits config or `46080`). |
| `ignore` | `""` | Newline-separated glob patterns to exclude (merged with config). |
| `disable` | `""` | Newline-separated check IDs or prefixes to disable (merged with config). |
| `python-version` | `"3.12"` | Python version passed to `actions/setup-python@v5`. |
| `write-summary` | `"true"` | Append the Markdown report to `GITHUB_STEP_SUMMARY`. |
| `annotate` | `"true"` | Emit `::error` and `::warning` workflow file annotations. |
| `comment-pr` | `"false"` | Upsert a sticky PR comment (skips non-PR events; warns gracefully on HTTP 403 fork PRs). |
| `github-token` | `${{ github.token }}` | Token used when `comment-pr` is enabled. |

### Action Outputs

| Output | Description |
| --- | --- |
| `exit-code` | Process exit code (`0`, `1`, or `2`). |
| `fail-count` | Count of `FAIL` findings. |
| `warn-count` | Count of `WARN` findings. |
| `info-count` | Count of `INFO` findings. |

## Local Development & Verification

```bash
python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m antigravity_audit . --strict
```

All runtime modules under `src/antigravity_audit/` stay strictly under 300 lines with zero third-party runtime dependencies. See [CHANGELOG.md](CHANGELOG.md) for release history.

## License

[MIT](LICENSE)
