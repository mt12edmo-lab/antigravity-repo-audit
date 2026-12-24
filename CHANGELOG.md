# Changelog

All notable changes to `antigravity-repo-audit` are documented in this file.

## [0.1.0] - 2026-12-24

Initial public release of `antigravity-repo-audit` (zero-dependency Python 3.10+ CLI and composite GitHub Action).

### Added

- **Core auditor package (`src/antigravity_audit/`):**
  - Rule discovery and stdlib YAML frontmatter validation (`RULE-001`–`RULE-007`), including camelCase trigger detection (`alwaysOn`, `modelDecision`, `alwaysApply`), nested `rules.json` registration checks, and the 24,000-byte per-rule ceiling.
  - Token and quota efficiency checks (`SIZE-001`, `BIN-001`, `LOCK-001`) for read-ceiling limits, committed binaries over 500 KB, and large lockfiles.
  - Agent skills and legacy workflow checks (`SKILL-001`–`SKILL-004`).
  - Verification loop and Remote Agents hygiene checks (`HYGIENE-001`–`HYGIENE-003`).
- **Configuration & noise control:**
  - Per-repository `.antigravity-audit.json` config auto-discovery plus `--config <path>` with strict validation and CLI merge semantics.
  - Repeatable `--disable <ID_OR_PREFIX>` check suppression (exact ID or category prefix) and `-q` / `--quiet` to hide `INFO` findings.
  - Nested directory-scoped `.gitignore` inheritance for monorepos.
- **CLI & formatters:** `text`, `markdown`, and `json` renderers with deterministic exit codes (`0` pass, `1` findings failure, `2` invalid input/config).
- **Composite GitHub Action (`action.yml` & `antigravity_audit.action`):**
  - Env-bound inputs (no shell interpolation), structured outputs (`exit-code`, `fail-count`, `warn-count`, `info-count`), and `GITHUB_STEP_SUMMARY` Markdown output.
  - Inline `::error` / `::warning` workflow annotations (`annotate: "true"` by default, zero extra permissions).
  - Opt-in sticky PR comment upsert (`comment-pr: "true"`) with graceful HTTP 403 handling on fork PRs.
- **CI, docs, and licensing:** Python `3.10`/`3.11`/`3.12` CI matrix with self-audit, module/AGENTS size guards, `README.md`, `AGENTS.md`, and MIT `LICENSE`.
