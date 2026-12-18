"""Result types. Frozen dataclasses with a ``to_dict`` whose keys are the stable JSON surface."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any


def to_dict(value: Any) -> Any:
    """Recursive plain-data form; ``bytes`` fields marked ``repr=False`` are omitted."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_dict(getattr(value, f.name)) for f in dataclasses.fields(value) if f.repr or f.metadata.get("json")}
    if isinstance(value, (list, tuple)):
        return [to_dict(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_dict(item) for key, item in value.items()}
    return value


def as_dict(value: Any) -> dict[str, Any]:
    result = to_dict(value)
    assert isinstance(result, dict)
    return result


@dataclass(frozen=True)
class Place:
    path: str
    kind: str
    role: str  # source | mirror | extra
    reason: str = ""
    count: int = 1

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class Project:
    root: str
    name: str | None
    ecosystem: str
    source_kind: str
    version: str
    source: Place
    mirrors: tuple[Place, ...] = ()
    extras: tuple[Place, ...] = ()
    notes: tuple[str, ...] = ()
    tag_prefix: str = "v"
    trailers: tuple[str, ...] = ("Spec: none (release bump made by autoversioner)",)  # lines of the commit's trailer paragraph

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class PlaceState:
    place: Place
    found: tuple[str, ...]
    ok: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class Finding:
    """One occurrence of an older version that no place rewrites and no declared exclusion covers."""

    path: str
    line: int
    version: str
    context: str  # what the occurrence is, so the reader knows why it counts
    hint: str  # the one thing to do about it
    excerpt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.version} ({self.context}); {self.hint}"


@dataclass(frozen=True)
class CheckReport:
    ok: bool
    version: str | None
    places: tuple[PlaceState, ...] = ()
    problems: tuple[str, ...] = ()
    stale: tuple[Finding, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class Change:
    place_kind: str
    old: str
    new: str
    line: int

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class Edit:
    path: str
    before_sha256: str
    after: bytes = field(repr=False)
    changes: tuple[Change, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


@dataclass(frozen=True)
class Plan:
    kind: str  # version | range
    old: str
    new: str
    project: Project
    edits: tuple[Edit, ...] = ()
    skipped: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def noop(self) -> bool:
        return not self.edits

    @property
    def touched(self) -> tuple[str, ...]:
        return tuple(sorted(edit.path for edit in self.edits))

    def to_dict(self) -> dict[str, Any]:
        data = as_dict(self)
        data["noop"] = self.noop
        data["touched"] = list(self.touched)
        return data


@dataclass(frozen=True)
class Receipt:
    root: str
    old: str
    new: str
    written: tuple[str, ...] = ()
    commit: str | None = None
    tag: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)
