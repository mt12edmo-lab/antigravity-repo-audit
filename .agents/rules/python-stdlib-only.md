---
trigger: glob
globs:
  - "**/*.py"
description: Enforce Python 3.10+ standard-library-only runtime code and modular files under 300 lines.
---

# Python Stdlib-Only Guidelines

- Use only the Python 3.10+ standard library inside `src/antigravity_audit/`.
  Do not import third-party packages or Python 3.11+-only modules (such as
  `tomllib`, `enum.StrEnum`, `typing.Self`, or `datetime.UTC`).
- Include `from __future__ import annotations` at the top of each module.
- Keep every Python file under `src/antigravity_audit/` strictly under 300 lines;
  extract cohesive helpers rather than growing monolithic modules.
- Write focused `unittest` cases in `tests/` for every new check or parser
  behavior and keep test fixtures minimal.
- Avoid reading or committing large lockfiles or binary artifacts.
