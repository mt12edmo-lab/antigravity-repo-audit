---
name: release-check
description: >-
  Run the full pre-release verification checklist for antigravity-repo-audit
  before tagging a release or opening a release PR. Use when asked to prepare
  a release, verify release readiness, or run pre-tag checks.
---

# Release Check

Follow these steps before tagging a release of `antigravity-repo-audit`.

## Steps

1. Run the unit test suite:
   ```bash
   python3 -m unittest discover -s tests -v
   ```
2. Run a strict self-audit in terminal, Markdown, and JSON formats:
   ```bash
   PYTHONPATH=src python3 -m antigravity_audit . --strict
   PYTHONPATH=src python3 -m antigravity_audit . --format markdown --strict
   PYTHONPATH=src python3 -m antigravity_audit . --format json --strict
   ```
3. Verify every package module stays under 300 lines and `AGENTS.md` stays under 3,000 bytes:
   ```bash
   wc -l src/antigravity_audit/*.py
   wc -c AGENTS.md
   ```
4. Confirm zero third-party runtime dependencies:
   - Check `pyproject.toml` has `dependencies = []`.
   - Confirm every import in `src/antigravity_audit/*.py` belongs to the Python stdlib or `antigravity_audit` (enforced by `tests/test_checks.py`).
5. Confirm `__version__` in `src/antigravity_audit/__init__.py` matches `version` in `pyproject.toml`.
6. Check `git status` and `git diff` to ensure the working tree is clean and only intended files are included.
