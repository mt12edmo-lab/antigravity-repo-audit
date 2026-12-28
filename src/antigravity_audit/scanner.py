"""Repository file scanner with default, .gitignore, and glob exclusions."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

LOCKFILE_NAMES = frozenset({
    "package-lock.json", "bun.lock", "bun.lockb", "yarn.lock", "pnpm-lock.yaml",
    "poetry.lock", "Cargo.lock", "Gemfile.lock", "composer.lock", "uv.lock",
    "Pipfile.lock", "flake.lock", "packages.lock.json",
})

DEFAULT_IGNORED_DIRS = frozenset({
    ".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".nox",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "dist", "build", ".eggs",
    ".next", ".nuxt", ".svelte-kit", ".cache", "coverage", "htmlcov", "target", "vendor",
})

DEFAULT_IGNORED_PREFIXES = ("tests/fixtures", "test/fixtures", "__fixtures__")

BINARY_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tiff", ".avif",
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".mp3", ".wav", ".flac", ".ogg", ".m4a",
    ".pdf", ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".jar", ".class", ".pyc", ".pyo",
    ".wasm", ".sqlite", ".sqlite3", ".db", ".parquet", ".npy", ".npz", ".pt", ".pth", ".onnx",
})

_BINARY_SAMPLE_BYTES = 8_192


@dataclass(frozen=True)
class ScannedFile:
    """Metadata for a file discovered inside the audited repository."""

    path: Path
    rel_path: str
    size_bytes: int
    is_binary: bool
    is_lockfile: bool


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """Translate a POSIX glob, including backslash escapes, into a regular expression."""
    out: list[str] = ["^"]
    idx = 0
    length = len(pattern)
    while idx < length:
        ch = pattern[idx]
        if ch == "\\" and idx + 1 < length:
            out.append(re.escape(pattern[idx + 1]))
            idx += 2
        elif ch == "*":
            if idx + 1 < length and pattern[idx + 1] == "*":
                if idx + 2 < length and pattern[idx + 2] == "/":
                    out.append("(?:.*/)?")
                    idx += 3
                else:
                    out.append(".*")
                    idx += 2
            else:
                out.append("[^/]*")
                idx += 1
        elif ch == "?":
            out.append("[^/]")
            idx += 1
        elif ch == "[":
            end = pattern.find("]", idx + 1)
            if end == -1:
                out.append(re.escape(ch))
                idx += 1
            else:
                out.append(pattern[idx : end + 1])
                idx = end + 1
        else:
            out.append(re.escape(ch))
            idx += 1
    out.append("$")
    return re.compile("".join(out))


def glob_match(rel_path: str, pattern: str) -> bool:
    """Match a POSIX relative path against a gitignore-style glob pattern."""
    norm_path = rel_path.strip("/")
    norm_pat = pattern.strip().replace("\\", "/").strip("/")
    if not norm_pat:
        return False
    regex = _glob_to_regex(norm_pat)
    if "/" in norm_pat:
        return bool(regex.match(norm_path)) or norm_path.startswith(norm_pat + "/")
    parts = norm_path.split("/")
    return bool(regex.match(parts[-1]) or regex.match(norm_path)) or any(
        regex.match(part) for part in parts[:-1]
    )


def load_gitignore_rules(directory: Path) -> list[tuple[bool, str]]:
    """Read ``directory/.gitignore`` into ``(is_negated, pattern)`` pairs."""
    gitignore = directory / ".gitignore"
    if not gitignore.is_file():
        return []
    try:
        content = gitignore.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rules: list[tuple[bool, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pat = line[1:].strip() if negated else line
        if pat:
            rules.append((negated, pat))
    return rules


def _matches_scoped_gitignore(rel_path: str, is_dir: bool, base_dir: str, pattern: str) -> bool:
    """Evaluate a directory-scoped ``.gitignore`` pattern against ``rel_path``."""
    if base_dir:
        prefix = base_dir + "/"
        if not rel_path.startswith(prefix):
            return False
        sub = rel_path[len(prefix) :]
    else:
        sub = rel_path
    dir_only = pattern.endswith("/")
    raw = pattern.rstrip("/")
    if not raw:
        return False
    anchored = raw.startswith("/") or ("/" in raw)
    regex = _glob_to_regex(raw.lstrip("/"))
    parts = sub.split("/")
    if anchored:
        if dir_only and is_dir and regex.match(sub):
            return True
        if not dir_only and regex.match(sub):
            return True
        return any(regex.match("/".join(parts[:idx])) for idx in range(1, len(parts)))
    if dir_only:
        return (is_dir and bool(regex.match(parts[-1]))) or any(regex.match(p) for p in parts[:-1])
    return any(regex.match(p) for p in parts)


def is_ignored(
    rel_path: str,
    is_dir: bool,
    gitignore_rules: Sequence[tuple[bool, str] | tuple[str, bool, str]],
    ignore_patterns: Sequence[str],
) -> bool:
    """Return True if ``rel_path`` is excluded by defaults, .gitignore, or CLI."""
    norm = rel_path.strip("/")
    if any(norm == p or norm.startswith(p + "/") for p in DEFAULT_IGNORED_PREFIXES):
        return True
    if any(glob_match(norm, pat) for pat in ignore_patterns):
        return True
    ignored = False
    for rule in gitignore_rules:
        if len(rule) == 3:
            base_dir, negated, pat = rule
        else:
            base_dir, (negated, pat) = "", rule
        if _matches_scoped_gitignore(norm, is_dir, base_dir, pat):
            ignored = not negated
    return ignored


def is_binary_file(path: Path) -> bool:
    """Heuristically classify a file as binary using extension and content bytes."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as fh:
            chunk = fh.read(_BINARY_SAMPLE_BYTES)
    except OSError:
        return False
    if not chunk:
        return False
    if b"\x00" in chunk:
        return True
    sample = chunk
    if len(chunk) == _BINARY_SAMPLE_BYTES:
        trim = 0
        while trim < 3 and len(sample) > trim and (sample[-1 - trim] & 0xC0) == 0x80:
            trim += 1
        if trim and len(sample) > trim and (sample[-1 - trim] & 0xC0) == 0xC0:
            sample = sample[: -1 - trim]
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def scan_repository(root: Path, ignore_patterns: Sequence[str] = ()) -> list[ScannedFile]:
    """Walk ``root`` deterministically and return non-ignored regular files."""
    resolved_root = root.resolve()
    dir_rules: dict[str, list[tuple[str, bool, str]]] = {}
    results: list[ScannedFile] = []

    for dirpath, dirnames, filenames in os.walk(resolved_root, topdown=True, followlinks=False):
        current = Path(dirpath)
        rel_dir = "" if current == resolved_root else current.relative_to(resolved_root).as_posix()
        parent_key = "" if "/" not in rel_dir else rel_dir.rsplit("/", 1)[0]
        active_rules = list(dir_rules.get(parent_key, ())) if rel_dir else []
        active_rules.extend((rel_dir, neg, pat) for neg, pat in load_gitignore_rules(current))
        dir_rules[rel_dir] = active_rules

        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            if dname in DEFAULT_IGNORED_DIRS or dname.endswith(".egg-info"):
                continue
            if (current / dname).is_symlink():
                continue
            rel_d = f"{rel_dir}/{dname}" if rel_dir else dname
            if not is_ignored(rel_d, True, active_rules, ignore_patterns):
                kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = current / fname
            if fpath.is_symlink() or not fpath.is_file():
                continue
            rel_f = f"{rel_dir}/{fname}" if rel_dir else fname
            if is_ignored(rel_f, False, active_rules, ignore_patterns):
                continue
            try:
                size_bytes = fpath.stat().st_size
            except OSError:
                continue
            results.append(
                ScannedFile(fpath, rel_f, size_bytes, is_binary_file(fpath), fname in LOCKFILE_NAMES)
            )
    return results
