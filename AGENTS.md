# AGENTS.md — antigravity-repo-audit

Lightweight Python 3.10+ CLI that audits Git repositories for Google Antigravity IDE, CLI, and Remote Agents readiness.

## Architecture

All runtime code lives under `src/antigravity_audit/` with zero third-party dependencies:

- `__init__.py` — version and public API exports
- `__main__.py` — `python3 -m antigravity_audit` entry point
- `cli.py` — `argparse` flags (`--format`, `--strict`, `--max-lines`, `--max-bytes`, `--ignore`) and exit codes
- `frontmatter.py` — stdlib YAML frontmatter parser
- `scanner.py` — deterministic file walker with `.gitignore`, default, and glob exclusions
- `checks.py` — rule, efficiency, skill, and hygiene checks
- `formatters.py` — `text`, `markdown`, and `json` renderers

## Rules

- **Standard library only:** Never add third-party runtime dependencies; target Python 3.10+.
- **Module size:** Keep every Python module under 300 lines.
- **Read efficiency:** Skip lockfiles (e.g., `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`, `bun.lock`) and generated artifacts when reading repository files.
- **Tests:** Keep unit tests in `tests/` using `unittest` and small mock fixtures under `tests/fixtures/`.

## Verification Commands

Run both before opening a PR or finishing changes:

```bash
python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m antigravity_audit . --strict
```
