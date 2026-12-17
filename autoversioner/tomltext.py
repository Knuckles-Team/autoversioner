"""Locate keys and string values inside TOML text without rewriting the text.

The standard library reads TOML but cannot write it. Edits here are span replacements, so comments, ordering,
quoting and line endings (LF or CRLF) outside the replaced span stay byte for byte. Every edit is re-parsed by the caller.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import Any

from autoversioner.errors import AutoversionerError

_BARE = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")


@dataclass(frozen=True)
class Table:
    path: tuple[str, ...]
    is_array: bool
    index: int  # position among the [[...]] tables of the same path
    start: int  # offset of the header
    end: int  # offset where the next header begins (or end of text)


@dataclass(frozen=True)
class Entry:
    table: Table | None  # None: the root table
    key: tuple[str, ...]
    start: int  # raw value span
    end: int
    line: int

    @property
    def full_key(self) -> tuple[str, ...]:
        return (self.table.path if self.table else ()) + self.key


def _fail(text: str, pos: int, what: str) -> AutoversionerError:
    line = text.count("\n", 0, pos) + 1
    return AutoversionerError("malformed", f"TOML {what} at line {line}")


def _skip_ws(text: str, i: int) -> int:
    while i < len(text) and text[i] in " \t":
        i += 1
    return i


def _skip_line_tail(text: str, i: int) -> int:
    """After a header or value: blanks and an optional comment up to the line end."""
    i = _skip_ws(text, i)
    if i < len(text) and text[i] == "#":
        while i < len(text) and text[i] != "\n":
            i += 1
    if i < len(text) and text[i] == "\r":
        i += 1
    if i < len(text) and text[i] not in "\n":
        raise _fail(text, i, "has trailing text after a value")
    return i


def _string_end(text: str, i: int) -> int:
    """``text[i]`` opens a string; return the offset just past its closing quote."""
    quote = text[i]
    if text.startswith(quote * 3, i):
        j = i + 3
        while True:
            k = text.find(quote * 3, j)
            if k < 0:
                raise _fail(text, i, "has an unterminated multi-line string")
            if quote == '"':
                backslashes = 0
                m = k - 1
                while m >= j and text[m] == "\\":
                    backslashes += 1
                    m -= 1
                if backslashes % 2:
                    j = k + 1
                    continue
            k += 3
            while text.startswith(quote, k):  # up to two extra quotes belong to the string
                k += 1
            return k
    j = i + 1
    while j < len(text) and text[j] != "\n":
        if quote == '"' and text[j] == "\\":
            j += 2
            continue
        if text[j] == quote:
            return j + 1
        j += 1
    raise _fail(text, i, "has an unterminated string")


def skip_value(text: str, i: int) -> int:
    """Return the offset just past the value that starts at ``i``."""
    if i >= len(text):
        raise _fail(text, i, "is missing a value")
    ch = text[i]
    if ch in "\"'":
        return _string_end(text, i)
    if ch in "[{":
        depth = 0
        while i < len(text):
            c = text[i]
            if c in "\"'":
                i = _string_end(text, i)
                continue
            if c == "#":
                while i < len(text) and text[i] != "\n":
                    i += 1
                continue
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        raise _fail(text, i, "has an unterminated array or table")
    j = i
    while j < len(text) and text[j] not in " \t\r\n,#]}":
        j += 1
    if j == i:
        raise _fail(text, i, "is missing a value")
    return j


def _parse_key(text: str, i: int) -> tuple[tuple[str, ...], int]:
    parts: list[str] = []
    while True:
        i = _skip_ws(text, i)
        if i >= len(text):
            raise _fail(text, i, "has a key without a value")
        if text[i] in "\"'":
            end = _string_end(text, i)
            parts.append(text[i + 1 : end - 1])
            i = end
        else:
            j = i
            while j < len(text) and text[j] in _BARE:
                j += 1
            if j == i:
                raise _fail(text, i, "has an invalid key")
            parts.append(text[i:j])
            i = j
        i = _skip_ws(text, i)
        if i < len(text) and text[i] == ".":
            i += 1
            continue
        return tuple(parts), i


def scan(text: str) -> tuple[list[Table], list[Entry]]:
    """Every table header and every ``key = value`` with the raw value span."""
    headers: list[tuple[tuple[str, ...], bool, int, int]] = []  # path, is_array, index, start
    raw: list[tuple[int, tuple[str, ...], int, int, int]] = []  # owner header (-1 root), key, start, end, line
    counts: dict[tuple[str, ...], int] = {}
    owner = -1
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n\ufeff":
            i += 1
        elif c == "#":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "[":
            start = i
            is_array = text.startswith("[[", i)
            path, i = _parse_key(text, i + (2 if is_array else 1))
            closing = "]]" if is_array else "]"
            if not text.startswith(closing, i):
                raise _fail(text, i, "has an unterminated table header")
            i = _skip_line_tail(text, i + len(closing))
            index = counts.get(path, 0)
            if is_array:
                counts[path] = index + 1
            headers.append((path, is_array, index, start))
            owner = len(headers) - 1
        else:
            key, j = _parse_key(text, i)
            j = _skip_ws(text, j)
            if j >= n or text[j] != "=":
                raise _fail(text, j, "has a key without '='")
            j = _skip_ws(text, j + 1)
            end = skip_value(text, j)
            raw.append((owner, key, j, end, text.count("\n", 0, j) + 1))
            i = _skip_line_tail(text, end)
    tables = [Table(path, is_array, index, start, headers[k + 1][3] if k + 1 < len(headers) else n) for k, (path, is_array, index, start) in enumerate(headers)]
    entries = [Entry(tables[o] if o >= 0 else None, key, s, e, line) for o, key, s, e, line in raw]
    return tables, entries


def validate(text: str, path: str) -> dict[str, Any]:
    """Parse with the standard library; a refusal names the file."""
    try:
        return tomllib.loads(text.removeprefix("\ufeff"))
    except tomllib.TOMLDecodeError as exc:
        raise AutoversionerError("malformed", f"invalid TOML: {exc}", path) from exc


def string_value(text: str, entry: Entry) -> tuple[int, int, str] | None:
    """For a single-line string value: the inner span (without quotes) and its text; else ``None``."""
    raw = text[entry.start : entry.end]
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'" and not raw.startswith(raw[0] * 3):
        return entry.start + 1, entry.end - 1, raw[1:-1]
    return None


def array_strings(text: str, entry: Entry) -> list[tuple[int, int, str]]:
    """The single-line strings that are direct elements of an array value (not of nested tables or arrays)."""
    out: list[tuple[int, int, str]] = []
    if not text.startswith("[", entry.start):
        return out
    i, depth = entry.start, 0
    while i < entry.end:
        c = text[i]
        if c in "\"'":
            end = _string_end(text, i)
            if depth == 1 and not text.startswith(c * 3, i):
                out.append((i + 1, end - 1, text[i + 1 : end - 1]))
            i = end
        elif c == "#":
            while i < entry.end and text[i] != "\n":
                i += 1
        else:
            if c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            i += 1
    return out
