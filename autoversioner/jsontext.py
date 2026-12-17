"""Locate string values inside JSON text without reserialising it.

``package.json`` and ``package-lock.json`` carry the repository's own indentation and key order; a dump would reformat them.
Edits are span replacements, so everything outside the replaced characters stays byte for byte.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from autoversioner.errors import AutoversionerError


@dataclass(frozen=True)
class JsonString:
    path: tuple[str | int, ...]
    start: int  # inner span, without the quotes
    end: int
    value: str
    line: int


class _Reader:
    def __init__(self, text: str, path: str) -> None:
        self.text, self.i, self.where = text, 0, path
        self.found: list[JsonString] = []

    def fail(self, what: str) -> AutoversionerError:
        return AutoversionerError("malformed", f"invalid JSON: {what}", self.where)

    def ws(self) -> None:
        t = self.text
        while self.i < len(t) and t[self.i] in " \t\r\n\ufeff":
            self.i += 1

    def string(self) -> tuple[int, int, str]:
        t = self.text
        start = self.i + 1
        j = start
        while j < len(t):
            if t[j] == "\\":
                j += 2
            elif t[j] == '"':
                break
            else:
                j += 1
        else:
            raise self.fail("unterminated string")
        self.i = j + 1
        return start, j, json.loads(t[start - 1 : j + 1])

    def value(self, path: tuple[str | int, ...]) -> None:
        self.ws()
        t = self.text
        if self.i >= len(t):
            raise self.fail("unexpected end")
        c = t[self.i]
        if c == '"':
            start, end, value = self.string()
            self.found.append(JsonString(path, start, end, value, t.count("\n", 0, start) + 1))
        elif c == "{":
            self.i += 1
            self.ws()
            if t[self.i : self.i + 1] == "}":
                self.i += 1
                return
            while True:
                self.ws()
                if t[self.i : self.i + 1] != '"':
                    raise self.fail("expected a key")
                _, _, key = self.string()
                self.ws()
                if t[self.i : self.i + 1] != ":":
                    raise self.fail("expected ':'")
                self.i += 1
                self.value(path + (key,))
                self.ws()
                if t[self.i : self.i + 1] == ",":
                    self.i += 1
                    continue
                if t[self.i : self.i + 1] == "}":
                    self.i += 1
                    return
                raise self.fail("expected ',' or '}'")
        elif c == "[":
            self.i += 1
            self.ws()
            if t[self.i : self.i + 1] == "]":
                self.i += 1
                return
            index = 0
            while True:
                self.value(path + (index,))
                index += 1
                self.ws()
                if t[self.i : self.i + 1] == ",":
                    self.i += 1
                    continue
                if t[self.i : self.i + 1] == "]":
                    self.i += 1
                    return
                raise self.fail("expected ',' or ']'")
        else:
            j = self.i
            while j < len(t) and t[j] not in ",]} \t\r\n":
                j += 1
            if j == self.i:
                raise self.fail("unexpected character")
            self.i = j


def strings(text: str, path: str) -> list[JsonString]:
    """Every string value in the document with its key path. Raises ``malformed`` for invalid JSON."""
    try:
        json.loads(text.removeprefix("\ufeff"))
    except ValueError as exc:
        raise AutoversionerError("malformed", f"invalid JSON: {exc}", path) from exc
    reader = _Reader(text, path)
    reader.value(())
    return reader.found
