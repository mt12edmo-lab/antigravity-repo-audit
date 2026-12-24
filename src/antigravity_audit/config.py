"""Per-repository JSON configuration loading, validation, and CLI merging."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

DEFAULT_CONFIG_FILENAME = ".antigravity-audit.json"
VALID_CONFIG_KEYS = frozenset(
    {"max_lines", "max_bytes", "ignore", "disable", "strict", "quiet"}
)
_INT_KEYS = ("max_lines", "max_bytes")
_BOOL_KEYS = ("strict", "quiet")
_LIST_KEYS = ("ignore", "disable")


class ConfigError(ValueError):
    """Raised when a configuration file or resolved option is invalid."""


@dataclass(frozen=True)
class AuditConfig:
    """Configurable thresholds, exclusions, and suppression options."""

    max_lines: int = 800
    max_bytes: int = 46_080
    ignore_patterns: tuple[str, ...] = ()
    disabled_checks: tuple[str, ...] = ()
    strict: bool = False
    quiet: bool = False

    @property
    def warn_lines(self) -> int:
        return max(1, (self.max_lines * 3) // 4)

    @property
    def warn_bytes(self) -> int:
        return max(1, (self.max_bytes * 35) // 45)


def normalize_check_filter(value: str) -> str:
    """Normalize a check ID or category prefix for case-insensitive matching."""
    return value.strip().upper()


def is_check_disabled(check_id: str, disabled: Sequence[str]) -> bool:
    """Return True if ``check_id`` matches any exact ID or category prefix."""
    cid = normalize_check_filter(check_id)
    for raw in disabled:
        rule = normalize_check_filter(raw)
        if rule and (cid == rule or cid.startswith(rule + "-")):
            return True
    return False


def _validate_positive_int(key: str, value: Any, source: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{source}: '{key}' must be a positive integer.")
    return value


def _validate_str_list(key: str, value: Any, source: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ConfigError(f"{source}: '{key}' must be a list of non-empty strings.")
    return [item.strip() for item in value]


def load_config_file(path: Path) -> dict[str, Any]:
    """Load and strictly validate a ``.antigravity-audit.json`` file."""
    source = str(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Failed to read config '{source}': {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: config root must be a JSON object.")
    unknown = sorted(set(raw) - VALID_CONFIG_KEYS)
    if unknown:
        raise ConfigError(
            f"{source}: unknown config key(s): {', '.join(unknown)}. "
            f"Valid keys: {', '.join(sorted(VALID_CONFIG_KEYS))}."
        )
    validated: dict[str, Any] = {}
    for key in _INT_KEYS:
        if key in raw:
            validated[key] = _validate_positive_int(key, raw[key], source)
    for key in _BOOL_KEYS:
        if key in raw:
            if not isinstance(raw[key], bool):
                raise ConfigError(f"{source}: '{key}' must be a boolean.")
            validated[key] = raw[key]
    for key in _LIST_KEYS:
        if key in raw:
            validated[key] = _validate_str_list(key, raw[key], source)
    return validated


def _dedupe(items: Sequence[str], *, upper: bool = False) -> tuple[str, ...]:
    cleaned = (
        normalize_check_filter(item) if upper else item.strip()
        for item in items
        if item and item.strip()
    )
    return tuple(dict.fromkeys(cleaned))


def resolve_config(
    target: Path,
    *,
    config_path: Path | None = None,
    max_lines: int | None = None,
    max_bytes: int | None = None,
    ignore: Sequence[str] = (),
    disable: Sequence[str] = (),
    strict: bool | None = None,
    quiet: bool | None = None,
) -> AuditConfig:
    """Resolve effective ``AuditConfig`` by merging config file and CLI flags."""
    file_cfg: dict[str, Any] = {}
    if config_path is not None:
        if not config_path.is_file():
            raise ConfigError(f"Config file not found: {config_path}")
        file_cfg = load_config_file(config_path)
    else:
        auto_path = target / DEFAULT_CONFIG_FILENAME
        if auto_path.is_file():
            file_cfg = load_config_file(auto_path)

    final_max_lines = file_cfg.get("max_lines", 800) if max_lines is None else max_lines
    final_max_bytes = file_cfg.get("max_bytes", 46_080) if max_bytes is None else max_bytes
    _validate_positive_int("max_lines", final_max_lines, "CLI")
    _validate_positive_int("max_bytes", final_max_bytes, "CLI")

    final_strict = file_cfg.get("strict", False) if strict is None else strict
    final_quiet = file_cfg.get("quiet", False) if quiet is None else quiet
    merged_ignore = _dedupe([*file_cfg.get("ignore", ()), *ignore])
    merged_disable = _dedupe([*file_cfg.get("disable", ()), *disable], upper=True)
    return AuditConfig(
        max_lines=final_max_lines,
        max_bytes=final_max_bytes,
        ignore_patterns=merged_ignore,
        disabled_checks=merged_disable,
        strict=final_strict,
        quiet=final_quiet,
    )
