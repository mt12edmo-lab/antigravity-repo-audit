"""Standard-library parser for simple YAML frontmatter blocks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_DELIM_OPEN_RE = re.compile(r"^---[ \t]*$")
_DELIM_CLOSE_RE = re.compile(r"^(?:---|\.\.\.)[ \t]*$")
_BLOCK_SCALAR_RE = re.compile(r"^([|>])([+-]?)$")
_ESCAPE_MAP = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


@dataclass(frozen=True)
class FrontmatterResult:
    """Result of parsing leading YAML frontmatter from Markdown text."""

    has_frontmatter: bool
    data: dict[str, Any]
    body: str
    error: str | None = None
    raw_keys: tuple[str, ...] = ()


def _strip_inline_comment(value: str) -> str:
    """Strip an unquoted `` # ...`` comment from a YAML scalar value."""
    in_single = in_double = escaped = False
    for idx, ch in enumerate(value):
        if escaped:
            escaped = False
            continue
        if in_double and ch == "\\":
            escaped = True
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "'" and not in_double:
            in_single = not in_single
        elif ch == "#" and not in_single and not in_double and (idx == 0 or value[idx - 1] in " \t"):
            return value[:idx].rstrip()
    return value.rstrip()


def _unquote(raw: str, quote: str) -> tuple[str | None, str | None]:
    """Decode a single- or double-quoted YAML string."""
    out: list[str] = []
    idx = 1
    while idx < len(raw):
        ch = raw[idx]
        if quote == '"' and ch == "\\":
            idx += 1
            if idx >= len(raw):
                return None, "Unterminated escape sequence in double-quoted string"
            out.append(_ESCAPE_MAP.get(raw[idx], "\\" + raw[idx]))
        elif ch == quote:
            if quote == "'" and idx + 1 < len(raw) and raw[idx + 1] == "'":
                out.append("'")
                idx += 2
                continue
            if raw[idx + 1 :].strip():
                return None, f"Unexpected trailing characters after closing quote: {raw!r}"
            return "".join(out), None
        else:
            out.append(ch)
        idx += 1
    label = "double" if quote == '"' else "single"
    return None, f"Unterminated {label}-quoted string"


def _parse_scalar(raw: str) -> tuple[Any, str | None]:
    """Parse a YAML scalar into str, bool, or None."""
    cleaned = _strip_inline_comment(raw.strip())
    if not cleaned:
        return "", None
    if cleaned[0] in ('"', "'"):
        return _unquote(cleaned, cleaned[0])
    lowered = cleaned.lower()
    if lowered == "true":
        return True, None
    if lowered == "false":
        return False, None
    if lowered in ("null", "~"):
        return None, None
    return cleaned, None


def _parse_flow_list(raw: str) -> tuple[list[Any] | None, str | None]:
    """Parse a single-line YAML flow list such as ``[\"a\", \"b\"]``."""
    stripped = _strip_inline_comment(raw.strip())
    if not stripped.endswith("]"):
        return None, f"Unterminated flow list: {stripped!r}"
    inner = stripped[1:-1].strip()
    if not inner:
        return [], None
    items: list[Any] = []
    buf: list[str] = []
    in_single = in_double = escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_double and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == "," and not in_single and not in_double:
            item, err = _parse_scalar("".join(buf))
            if err:
                return None, err
            items.append(item)
            buf = []
        else:
            buf.append(ch)
    if in_single or in_double:
        return None, f"Unterminated quote inside flow list: {stripped!r}"
    if buf:
        item, err = _parse_scalar("".join(buf))
        if err:
            return None, err
        items.append(item)
    return items, None


def _read_block_scalar(lines: list[str], start: int, style: str, chomp: str) -> tuple[str, int]:
    """Consume an indented YAML block scalar (``|`` or ``>``)."""
    raw_lines: list[str] = []
    idx = start
    while idx < len(lines):
        line = lines[idx]
        if line.strip() == "":
            raw_lines.append("")
            idx += 1
            continue
        if len(line) - len(line.lstrip(" ")) == 0:
            break
        raw_lines.append(line)
        idx += 1
    indents = [len(ln) - len(ln.lstrip(" ")) for ln in raw_lines if ln.strip()]
    min_indent = min(indents) if indents else 0
    dedented = [ln[min_indent:] if len(ln) >= min_indent else "" for ln in raw_lines]
    trailing_blanks = 0
    while dedented and dedented[-1] == "":
        dedented.pop()
        trailing_blanks += 1
    if style == "|":
        text = "\n".join(dedented)
    else:
        paragraphs: list[str] = []
        current: list[str] = []
        for ln in dedented:
            if ln == "":
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
                paragraphs.append("")
            else:
                current.append(ln.strip())
        if current:
            paragraphs.append(" ".join(current))
        text = "\n".join(paragraphs)
    if chomp == "-":
        return text, idx
    if chomp == "+":
        return text + ("\n" * (trailing_blanks + 1 if text or trailing_blanks else 0)), idx
    return (text + "\n" if text else ""), idx


def _parse_block_list(lines: list[str], start: int) -> tuple[list[Any] | None, int, str | None]:
    """Consume indented ``- item`` block list entries."""
    items: list[Any] = []
    idx = start
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        if len(line) - len(line.lstrip(" ")) == 0 or (not stripped.startswith("- ") and stripped != "-"):
            break
        value, err = _parse_scalar("" if stripped == "-" else stripped[2:])
        if err:
            return None, idx, err
        items.append(value)
        idx += 1
    return items, idx, None


def _consume_empty_value(lines: list[str], idx: int) -> tuple[Any, int, str | None]:
    """Parse an indented block list or continuation lines following ``key:``."""
    look = idx
    while look < len(lines) and (not lines[look].strip() or lines[look].strip().startswith("#")):
        look += 1
    if look >= len(lines) or lines[look][:1] not in (" ", "\t"):
        return None, idx, None
    next_stripped = lines[look].strip()
    if next_stripped.startswith("- ") or next_stripped == "-":
        return _parse_block_list(lines, look)
    parts: list[str] = []
    idx = look
    while idx < len(lines) and (not lines[idx].strip() or lines[idx][:1] in (" ", "\t")):
        if lines[idx].strip():
            parts.append(lines[idx].strip())
        idx += 1
    return " ".join(parts), idx, None


def _parse_mapping_lines(lines: list[str]) -> tuple[dict[str, Any], tuple[str, ...], str | None]:
    """Parse top-level YAML key/value mapping lines."""
    data: dict[str, Any] = {}
    keys: list[str] = []
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        if line[0] in (" ", "\t"):
            return {}, tuple(keys), f"Unexpected indentation at frontmatter line {idx + 2}: {line!r}"
        if ":" not in line:
            return {}, tuple(keys), f"Expected 'key: value' at frontmatter line {idx + 2}: {line!r}"
        key, rest = line.split(":", 1)
        key = key.strip()
        if not _KEY_RE.match(key):
            return {}, tuple(keys), f"Invalid frontmatter key {key!r} at line {idx + 2}"
        idx += 1
        rest_stripped = rest.strip()
        scalar_match = _BLOCK_SCALAR_RE.match(rest_stripped)
        if scalar_match:
            val, idx = _read_block_scalar(lines, idx, scalar_match.group(1), scalar_match.group(2))
        elif rest_stripped.startswith("["):
            val, err = _parse_flow_list(rest_stripped)
            if err:
                return {}, tuple(keys), err
        elif not rest_stripped or rest_stripped.startswith("#"):
            val, idx, err = _consume_empty_value(lines, idx)
            if err:
                return {}, tuple(keys), err
        else:
            val, err = _parse_scalar(rest_stripped)
            if err:
                return {}, tuple(keys), err
            if isinstance(val, str) and rest_stripped[0] not in ('"', "'"):
                cont = [val]
                while idx < len(lines) and lines[idx][:1] in (" ", "\t") and lines[idx].strip():
                    cont.append(lines[idx].strip())
                    idx += 1
                val = " ".join(cont)
        data[key] = val
        if key not in keys:
            keys.append(key)
    return data, tuple(keys), None


def parse_frontmatter(text: str) -> FrontmatterResult:
    """Parse leading YAML frontmatter from ``text`` using Python stdlib only."""
    cleaned = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = cleaned.split("\n")
    if not lines or not _DELIM_OPEN_RE.match(lines[0]):
        return FrontmatterResult(has_frontmatter=False, data={}, body=cleaned)
    end_idx = next((i for i in range(1, len(lines)) if _DELIM_CLOSE_RE.match(lines[i])), None)
    if end_idx is None:
        return FrontmatterResult(
            has_frontmatter=True, data={}, body="", error="Unterminated YAML frontmatter block"
        )
    data, raw_keys, err = _parse_mapping_lines(lines[1:end_idx])
    return FrontmatterResult(
        has_frontmatter=True, data=data, body="\n".join(lines[end_idx + 1 :]), error=err, raw_keys=raw_keys
    )
