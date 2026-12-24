"""Zero-dependency Antigravity repository readiness auditor."""

from __future__ import annotations

from .checks import AuditReport, Finding, run_audit
from .config import AuditConfig, ConfigError, load_config_file, resolve_config
from .frontmatter import FrontmatterResult, parse_frontmatter

__version__ = "0.1.0"

__all__ = [
    "AuditConfig",
    "AuditReport",
    "ConfigError",
    "Finding",
    "FrontmatterResult",
    "__version__",
    "load_config_file",
    "parse_frontmatter",
    "resolve_config",
    "run_audit",
]
