# antigravity-repo-audit

Lightweight, zero-dependency Python 3.10+ CLI and composite GitHub Action that audits Git repositories for **Google Antigravity IDE, CLI, and Remote Agents** readiness.

Flags silent rule-loading failures, monoliths exceeding single-read ceilings, oversized binaries, undocumented lockfiles, invalid skill manifests, legacy workflows, and missing verification loops — using only the Python standard library.

## Implemented Checks

| Check ID | Severity | What it checks |
| --- | --- | --- |
| `RULE-001` | `WARN` / `FAIL` | Root `AGENTS.md` or `GEMINI.md` exists (`WARN` if missing; `FAIL` if `> 24,000` bytes). |
| `RULE-002` | `WARN` | Flags nested `CLAUDE.md`, `AGENTS.md`, or `GEMINI.md` files ignored when opened at repo root. |
| `RULE-003` | `INFO` | Notes legacy `.agent/rules/` directory and recommends migrating to `.agents/rules/`. |
| `RULE-004` | `FAIL` | Flags nested `.agents/rules/**` `.md` files not registered in `.agents/rules.json` (or invalid JSON). |
| `RULE-005` | `FAIL` | Requires leading YAML frontmatter and valid snake_case `trigger` (`always_on`, `model_decision`, `glob`, `manual`); flags camelCase mistakes such as `alwaysOn`, `modelDecision`, and `alwaysApply`. |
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

## CLI Quick Start

Run directly from a checkout (no install required):

```bash
PYTHONPATH=src python3 -m antigravity_audit .
```

Or install locally as a console script:

```bash
pip install .
antigravity-audit . --format markdown --strict
```

### Flags

| Flag | Default | Description |
| --- | --- | --- |
| `path` | `.` | Repository directory to audit. |
| `--format text\|markdown\|json` | `text` | Output format for terminal, PR comments/job summaries, or tooling. |
| `--strict` | `false` | Exit non-zero on `WARN` findings in addition to `FAIL`. |
| `--max-lines <int>` | `800` | Maximum line count before `FAIL` (`WARN` scales to 75%). |
| `--max-bytes <int>` | `46080` | Maximum byte size before `FAIL` (`WARN` scales to 35/45). |
| `--ignore <glob>` | *(none)* | Repeatable custom glob exclusion pattern. |
| `--version` | — | Print installed version and exit. |

### Exit Codes

- `0` — Pass (no `FAIL`, and no `WARN` when `--strict` is set; `INFO` never fails).
- `1` — Audit failure (`FAIL` findings, or `WARN` findings under `--strict`).
- `2` — Invalid CLI invocation (missing/non-directory path or non-positive thresholds).

## GitHub Action Usage

```yaml
name: Antigravity Audit

on: [pull_request]

jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: mt12edmo-lab/antigravity-repo-audit-@main
        with:
          path: "."
          format: "markdown"
          strict: "false"
          write-summary: "true"
```

### Action Inputs

| Input | Default | Description |
| --- | --- | --- |
| `path` | `"."` | Repository directory to audit. |
| `format` | `"markdown"` | Report format printed to stdout (`text`, `markdown`, `json`). |
| `strict` | `"false"` | Fail on `WARN` findings as well as `FAIL`. |
| `max-lines` | `"800"` | Maximum line count before `FAIL`. |
| `max-bytes` | `"46080"` | Maximum byte size before `FAIL`. |
| `ignore` | `""` | Newline-separated glob patterns to exclude. |
| `python-version` | `"3.12"` | Python version passed to `actions/setup-python@v5`. |
| `write-summary` | `"true"` | Append the Markdown report to `GITHUB_STEP_SUMMARY`. |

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

All runtime modules under `src/antigravity_audit/` stay strictly under 300 lines with zero third-party runtime dependencies.

## License

[MIT](LICENSE)
