"""Zero-dependency Antigravity repository readiness auditor."""

from __future__ import annotations

from .checks import AuditConfig, AuditReport, Finding, run_audit
from .frontmatter import FrontmatterResult, parse_frontmatter

__version__ = "0.1.0"

__all__ = [
    "AuditConfig",
    "AuditReport",
    "Finding",
    "FrontmatterResult",
    "__version__",
    "parse_frontmatter",
    "run_audit",
]
