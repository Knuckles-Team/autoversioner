"""Rewrite the range of one named dependency by the contract policy: ``>=floor,<next breaking version``.

Reads and edits ``pyproject.toml``, ``requirements*.txt``, ``Cargo.toml`` and ``package.json`` as text spans, so everything
else in a file is untouched. Lock files are never edited: relocking is the caller's step.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from autoversioner import jsontext, tomltext
from autoversioner.detect import canonical, inspect
from autoversioner.errors import AutoversionerError
from autoversioner.model import Change, Edit, Place, Plan, Project
from autoversioner.tree import DiskTree, Tree
from autoversioner.version import Version

_STYLES = ("pep440", "cargo", "npm")
_REQUIREMENT = re.compile(
    r"^(?P<lead>\s*)(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>\(?[<>=!~][^;#]*?\)?)?(?P<gap>\s*)(?P<marker>;[^#]*?)?(?P<tail>\s*(?:#.*)?)$"
)
_PINNED = re.compile(r"^\s*===?\s*[^,\s]+\s*$")


_ALIASES = {"python": "pep440", "rust": "cargo", "node": "npm"}


def contract_range(floor: str, ceiling: str | None = None, style: str = "pep440", *, breaking: str | None = None) -> str:
    """``>=floor,<ceiling``; with no ceiling the next breaking version.

    ``breaking`` is ``"major"`` or ``"minor"``; unset, it is ``"minor"`` below 1.0 and ``"major"`` from 1.0.
    ``style`` is ``pep440``, ``cargo`` or ``npm`` (``python``, ``rust``, ``node`` are accepted).
    """
    style = _ALIASES.get(style, style)
    if style not in _STYLES:
        raise AutoversionerError("bad-version", f"unknown range style {style!r}")
    low = Version.parse(floor)
    if ceiling is not None:
        if not re.fullmatch(r"\d+(\.\d+){0,2}", ceiling):
            raise AutoversionerError("bad-version", f"{ceiling!r} is not a version ceiling")
        high = ceiling
    else:
        kind = breaking or ("minor" if low.major == 0 else "major")
        if kind not in ("major", "minor"):
            raise AutoversionerError("bad-version", f"breaking must be 'major' or 'minor', not {kind!r}")
        high = f"{low.major}.{low.minor + 1}" if kind == "minor" else str(low.major + 1)
    sep = {"pep440": ",", "cargo": ", ", "npm": " "}[style]
    return f">={low.render('semver' if style != 'pep440' else 'pep440')}{sep}<{high}"


def rewrite_requirement(requirement: str, floor: str, ceiling: str | None = None) -> str:
    """One PEP 508 requirement with its range replaced; extras, marker and trailing comment are kept."""
    match = _REQUIREMENT.match(requirement)
    if match is None:
        raise AutoversionerError("malformed", f"{requirement!r} is not a requirement string")
    spec = (match["spec"] or "").strip()
    new = f"=={Version.parse(floor)}" if _PINNED.match(spec) else contract_range(floor, ceiling, "pep440")
    marker = (match["marker"] or "").rstrip()
    gap = match["gap"] if marker else ""
    return f"{match['lead']}{match['name']}{match['extras'] or ''}{new}{gap}{marker}{match['tail'] if marker else match['gap'] + match['tail']}"


class _Collector:
    def __init__(self, tree: Tree, dependency: str, floor: str, ceiling: str | None) -> None:
        self.tree, self.dep, self.floor, self.ceiling = tree, dependency, floor, ceiling
        self.pieces: dict[str, list[tuple[int, int, str, str, int]]] = {}  # path -> start,end,old,new,line
        self.skipped: list[str] = []

    def add(self, path: str, start: int, end: int, old: str, new: str, line: int) -> None:
        if old != new:
            self.pieces.setdefault(path, []).append((start, end, old, new, line))
        else:
            self.pieces.setdefault(path, [])

    # python
    def requirement(self, path: str, text: str, start: int, end: int) -> bool:
        body = text[start:end]
        match = _REQUIREMENT.match(body)
        if match is None or canonical(match["name"]) != canonical(self.dep):
            return False
        if re.search(r"@|://", body):
            self.skipped.append(f"{path}: {body.strip()} (URL requirement)")
            return True
        new = rewrite_requirement(body, self.floor, self.ceiling)
        self.add(path, start, end, body, new, text.count("\n", 0, start) + 1)
        return True

    def pyproject(self, path: str) -> None:
        doc = tomltext.scan(self.tree.text(path) or "")
        text = self.tree.text(path) or ""
        tomltext.validate(text, path)
        for entry in doc[1]:
            key = entry.full_key
            home = (
                key == ("project", "dependencies")
                or key == ("build-system", "requires")
                or (len(key) == 3 and key[:2] == ("project", "optional-dependencies"))
                or (len(key) == 2 and key[0] == "dependency-groups")
            )
            if home:
                for start, end, _ in tomltext.array_strings(text, entry):
                    self.requirement(path, text, start, end)

    def requirements_txt(self, path: str) -> None:
        text = self.tree.text(path) or ""
        pos = 0
        for line in text.splitlines(keepends=True):
            body = line.rstrip("\r\n")
            if body.strip() and not body.lstrip().startswith(("#", "-", "git+", "http")):
                self.requirement(path, text, pos, pos + len(body))
            pos += len(line)

    # cargo
    def cargo(self, path: str) -> None:
        text = self.tree.text(path) or ""
        tomltext.validate(text, path)
        _, entries = tomltext.scan(text)
        tables = ("dependencies", "dev-dependencies", "build-dependencies")
        for entry in entries:
            key = entry.full_key
            at = next((i for i, part in enumerate(key) if part in tables), None)
            if at is None or len(key) <= at + 1 or key[at + 1] != self.dep:
                continue
            rest = key[at + 2 :]
            raw = text[entry.start : entry.end]
            if not rest:
                if raw[:1] in "\"'":
                    value = tomltext.string_value(text, entry)
                    if value:
                        self.add(path, value[0], value[1], value[2], self._cargo_new(value[2]), entry.line)
                elif raw.startswith("{"):
                    inner = re.search(r"\bversion\s*=\s*([\"'])([^\"']*)\1", raw)
                    if inner:
                        start = entry.start + inner.start(2)
                        self.add(path, start, start + len(inner.group(2)), inner.group(2), self._cargo_new(inner.group(2)), entry.line)
                    else:
                        self.skipped.append(f"{path}: {self.dep} has no version (path, git or workspace dependency)")
            elif rest == ("version",):
                value = tomltext.string_value(text, entry)
                if value:
                    self.add(path, value[0], value[1], value[2], self._cargo_new(value[2]), entry.line)

    def _cargo_new(self, old: str) -> str:
        if re.fullmatch(r"\s*=\s*[\d.]+\s*", old):
            return f"={Version.parse(self.floor)}"
        return contract_range(self.floor, self.ceiling, "cargo")

    # npm
    def package_json(self, path: str) -> None:
        text = self.tree.text(path) or ""
        for item in jsontext.strings(text, path):
            if len(item.path) == 2 and item.path[0] in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies") and item.path[1] == self.dep:
                if re.match(r"^(workspace:|file:|link:|git|https?:|[\w.-]+/[\w.-]+$)", item.value):
                    self.skipped.append(f"{path}: {self.dep}@{item.value} (protocol dependency)")
                    continue
                new = Version.parse(self.floor).render("semver") if re.fullmatch(r"=?\d[\d.]*", item.value) else contract_range(self.floor, self.ceiling, "npm")
                self.add(path, item.start, item.end, item.value, new, item.line)


def plan_range(root: str | Path | Tree, dependency: str, floor: str, ceiling: str | None = None) -> Plan:
    """Plan the rewrite of ``dependency`` everywhere it is declared. Raises ``no-dependency`` when it is declared nowhere."""
    tree = root if isinstance(root, Tree) else DiskTree(root)
    Version.parse(floor)
    collector = _Collector(tree, dependency, floor, ceiling)
    for rel in tree.files():
        base = rel.rsplit("/", 1)[-1]
        if rel.count("/") > 2:
            continue
        if base == "pyproject.toml":
            collector.pyproject(rel)
        elif base == "Cargo.toml":
            collector.cargo(rel)
        elif base == "package.json" and "node_modules" not in rel:
            collector.package_json(rel)
        elif re.fullmatch(r"requirements[\w.-]*\.txt|[\w.-]*requirements\.txt", base):
            collector.requirements_txt(rel)
    if not collector.pieces and not collector.skipped:
        raise AutoversionerError("no-dependency", f"{dependency} is not declared in this repository")
    edits: list[Edit] = []
    for path in sorted(collector.pieces):
        pieces = sorted(collector.pieces[path])
        if not pieces:
            continue
        raw = tree.read(path)
        assert raw is not None
        text = raw.decode("utf-8")
        for (_, end, *_), (start, *_) in zip(pieces, pieces[1:], strict=False):
            if start < end:
                raise AutoversionerError("malformed", "two ranges overlap", path)
        out = text
        for start, end, _old, new, _line in reversed(pieces):
            out = out[:start] + new + out[end:]
        if path.endswith(".toml"):
            tomltext.validate(out, path)
        elif path.endswith(".json"):
            json.loads(out.removeprefix("\ufeff"))
        edits.append(
            Edit(
                path,
                hashlib.sha256(raw).hexdigest(),
                out.encode("utf-8"),
                tuple(Change("range", o.strip(), n.strip(), ln) for _, _, o, n, ln in pieces),
            )
        )
    from autoversioner.plan import _with_root

    try:
        project = inspect(tree).project
    except AutoversionerError:
        project = Project(".", None, "unknown", "none", "", Place("", "none", "source"))

    return Plan("range", f"{dependency}", contract_range(floor, ceiling), _with_root(project, tree), tuple(edits), tuple(collector.skipped))
