"""Find every remaining occurrence of an older version in the whole tree, and say what each one is.

Places are still found from metadata and edited by span. This module never rewrites anything: it reads the files
that remain after a plan and names each occurrence of an older version that nothing rewrote. An occurrence is
excused only by its type (a third-party dependency pin, a lock entry of another package, changelog history) or by
a declared exclusion that carries a reason. Everything else is a finding, and a finding refuses the change.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from autoversioner import jsontext, tomltext
from autoversioner.errors import AutoversionerError
from autoversioner.model import Finding
from autoversioner.tree import Tree, clean_relative
from autoversioner.version import token_leads_cleanly, token_pattern

_NORMALISE = re.compile(r"[-_.]+")
_CHANGELOG = re.compile(r"^(changelog|changes|history|news|releases?|release[-_ ]notes)(\.[a-z]+)?$", re.IGNORECASE)
_REQUIREMENTS = re.compile(r"^(requirements|constraints)[^/]*\.txt$", re.IGNORECASE)
_ENTRY_NAME = re.compile(r"""^\s*(?:-\s+)?['"/]*(@?[^@\s'"/:][^@\s'"]*)@""")
_ENTRY_NAME_SCOPED = re.compile(r"""^\s*(?:-\s+)?['"/]*(@[^/\s'"]+/[^@\s'"]+)@""")
_TOML_DEP_SEGMENTS = ("dependencies", "dev-dependencies", "build-dependencies", "optional-dependencies", "dependency-groups", "requires", "constraint-dependencies", "override-dependencies")
_JSON_DEP_KEYS = frozenset({"dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "overrides", "resolutions", "bundledDependencies"})
_PEP508_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_PIN_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
#: Directories whose files belong to someone else or are test data: a version in them is never ours.
_THIRD_PARTY_DIRS = frozenset({"vendor", "vendored", "third_party", "third-party", "thirdparty", "node_modules", "site-packages", "testdata", "fixtures", "tests", "test", "__tests__"})
_TEST_FILE = re.compile(r"^(test_.*|conftest)\.py$|(_tests?\.(py|rs|go)|^tests?\.rs|\.(test|spec)\.[cm]?[jt]sx?)$")
#: What ties a bare version in text to this project: it follows our own name, or a word that says it is a version.
_VERSION_WORD = re.compile(r"(?<![A-Za-z0-9_])(?:version|release|tag)[\s\"'=:]{1,5}v?$", re.IGNORECASE)
_TIE_WINDOW = 32
_LOCK_COMMANDS = {
    "poetry.lock": "run `poetry lock`",
    "yarn.lock": "run `yarn install --mode update-lockfile`",
    "pnpm-lock.yaml": "run `pnpm install --lockfile-only`",
    "uv.lock": "run `uv lock`",
    "cargo.lock": "run `cargo update --workspace --offline`",
    "package-lock.json": "run `npm install --package-lock-only`",
}


def canonical(name: str) -> str:
    return _NORMALISE.sub("-", name).lower()


@dataclass(frozen=True)
class Exclude:
    """A declared exclusion: a path or glob, a reason, and optionally text the line must contain."""

    path: str | None
    glob: re.Pattern[str] | None
    reason: str
    contains: str | None = None

    def covers(self, rel: str, line: str) -> bool:
        hit = rel == self.path if self.path is not None else bool(self.glob and self.glob.match(rel))
        return hit and (self.contains is None or self.contains in line)


def parse_excludes(tree: Tree, cfg: dict[str, Any], glob: Any) -> tuple[Exclude, ...]:
    """The ``exclude`` entries of the configuration. Each needs a reason and names exactly one of ``path`` and ``glob``."""
    found: list[Exclude] = []
    for item in cfg.get("exclude", []):
        if not isinstance(item, dict) or not str(item.get("reason", "")).strip():
            raise AutoversionerError("malformed", "every declared exclusion needs a non-empty reason")
        if ("path" in item) == ("glob" in item):
            raise AutoversionerError("malformed", "a declared exclusion names exactly one of path and glob")
        contains = item.get("contains")
        if contains is not None and not (isinstance(contains, str) and contains):
            raise AutoversionerError("malformed", "a declared exclusion's contains must be non-empty text")
        if "path" in item:
            rel = clean_relative(str(item["path"]))
            if not tree.exists(rel):
                raise AutoversionerError("malformed", "a declared exclusion names a file that does not exist", rel)
            found.append(Exclude(rel, None, str(item["reason"]), contains))
        else:
            pattern = glob(clean_relative(str(item["glob"])))
            if not any(pattern.match(rel) for rel in tree.swept()):
                raise AutoversionerError("malformed", f"the exclusion glob {item['glob']!r} matches no file")
            found.append(Exclude(None, pattern, str(item["reason"]), contains))
    return tuple(found)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _line_text(text: str, offset: int) -> str:
    start = text.rfind("\n", 0, offset) + 1
    end = text.find("\n", offset)
    return text[start : len(text) if end < 0 else end].strip()


def _dependency_name(spec: str) -> str | None:
    found = _PEP508_NAME.match(spec)
    return canonical(found.group(1)) if found else None


def _toml_context(rel: str, text: str, offset: int, own: frozenset[str]) -> tuple[str | None, str | None]:
    """``(excuse, internal)`` for an occurrence in TOML: an excuse when it is a third-party value, ``internal`` when it names our own package."""
    try:
        tables, entries = tomltext.scan(text)
    except AutoversionerError:
        return None, None
    base = rel.rsplit("/", 1)[-1].lower()
    if base in ("uv.lock", "cargo.lock", "poetry.lock"):
        owner = [t for t in tables if t.path == ("package",) and t.is_array and t.start <= offset]
        if not owner:
            return "lock-entry", None
        table = owner[-1]
        name_entry = next((e for e in entries if e.table is table and e.key == ("name",)), None)
        named = tomltext.string_value(text, name_entry) if name_entry else None
        own_entry = named is not None and canonical(named[2]) in own
        version = next((e for e in entries if e.table is table and e.key == ("version",)), None)
        if own_entry and version is not None and version.start <= offset < version.end:
            return None, "lock"
        return "third-party-lock-entry", None
    entry = next((e for e in entries if e.start <= offset < e.end), None)
    if entry is None:
        return None, None
    key = entry.full_key
    at = next((i for i, part in enumerate(key) if part in _TOML_DEP_SEGMENTS), None)
    if at is None:
        return None, None
    raw = text[entry.start : entry.end]
    if raw.startswith("["):
        for start, end, value in tomltext.array_strings(text, entry):
            if start <= offset < end:
                name = _dependency_name(value)
                return (None, "dependency") if name in own else ("third-party-dependency", None)
        return "third-party-dependency", None
    names = [part for part in key[at + 1 :] if part not in ("version", "path", "git", "features", "optional", "default-features")]
    name = canonical(names[0]) if names else None
    if name is None:
        return "third-party-dependency", None
    return (None, "dependency") if name in own else ("third-party-dependency", None)


def _json_context(rel: str, text: str, offset: int, own: frozenset[str]) -> tuple[str | None, str | None]:
    try:
        found = jsontext.strings(text, rel)
    except AutoversionerError:
        return None, None
    hit = next((s for s in found if s.start <= offset < s.end), None)
    if hit is None:
        return None, None
    base = rel.rsplit("/", 1)[-1].lower()
    path = hit.path
    if base in ("package-lock.json", "npm-shrinkwrap.json"):
        if len(path) >= 2 and path[0] == "packages" and path[1] != "":
            return "third-party-lock-entry", None
        if path and path[0] == "dependencies":
            return "third-party-lock-entry", None
        return None, None
    for index, part in enumerate(path):
        if isinstance(part, str) and part in _JSON_DEP_KEYS and index + 1 < len(path):
            name = path[index + 1]
            return (None, "dependency") if isinstance(name, str) and canonical(name) in own else ("third-party-dependency", None)
    return None, None


def _requirements_context(text: str, offset: int, own: frozenset[str]) -> tuple[str | None, str | None]:
    found = _PIN_NAME.match(_line_text(text, offset))
    if found is None:
        return None, None
    return (None, "dependency") if canonical(found.group(1)) in own else ("third-party-dependency", None)


def _entry_lock_context(text: str, offset: int, own: frozenset[str]) -> tuple[str | None, str | None]:
    """yarn.lock and pnpm-lock.yaml: the nearest entry key above the occurrence says whose entry it is. An unknown entry counts."""
    lines = text[:offset].split("\n")
    for line in reversed(lines):
        found = _ENTRY_NAME_SCOPED.match(line) or _ENTRY_NAME.match(line)
        if found:
            return ("third-party-lock-entry", None) if canonical(found.group(1)) not in own else (None, "lock")
    return None, "lock"


def _hint(rel: str, internal: str | None, base: str) -> tuple[str, str]:
    """``(context, hint)`` for an occurrence nothing excuses."""
    if internal == "lock" or base in _LOCK_COMMANDS:
        return "a lock entry of our own package", _LOCK_COMMANDS.get(base, "regenerate the lock file") + ", or declare it under `manifest`"
    if internal == "dependency":
        return "a pin on our own package", "move the range with `autoversioner range`, or exclude it with a reason"
    if base in ("package.json", "cargo.toml", "pyproject.toml") and "/" in rel:
        return "a nested manifest that carries the version", "declare it under `manifest` with a reason, or exclude it with a reason"
    return "text that names the version", "declare it under `extra` with a template, or exclude it with a reason"


def _third_party_path(rel: str) -> bool:
    """A vendored or third-party tree, test code or data, a go checksum list or a third-party source list: not ours to version."""
    parts = rel.lower().split("/")
    base = parts[-1]
    return bool(_THIRD_PARTY_DIRS.intersection(parts[:-1])) or bool(_TEST_FILE.search(base)) or base == "go.sum" or base.startswith(("third-party", "third_party", "thirdparty"))


def _ours(text: str, offset: int, own: frozenset[str]) -> bool:
    """Does the version at ``offset`` plausibly name this project's own version? It must stand right after our own name
    (``demo-2.27.0``, ``demo 2.27.0``, ``demo==2.27.0``) or right after the word ``version``, ``release`` or ``tag``.
    A number elsewhere on the line, such as one in a list of other packages' versions, does not."""
    start = max(text.rfind("\n", 0, offset) + 1, offset - _TIE_WINDOW)
    before = text[start:offset]
    if _VERSION_WORD.search(before):
        return True
    squeezed = _NORMALISE.sub("-", before).lower()
    return any(re.search(re.escape(name) + r"[a-z0-9-]{0,12}[\s=<>~!@:]{0,4}v?$", squeezed) for name in own)


def sweep(tree: Tree, versions: Iterable[str], own_names: Iterable[str], excludes: tuple[Exclude, ...] = (), *, owned_only: bool = False) -> list[Finding]:
    """Every occurrence of any of ``versions`` in the swept files that no type excuses and no exclusion covers.

    With ``owned_only`` (the versions are merely ones this repository once tagged, so another product may share the
    number) a version in a vendored or third-party tree or in test code, and a bare version in text that neither follows our own name
    nor a word like ``version`` or ``release``, is not ours and is not counted.
    """
    wanted = sorted({v for v in versions if v})
    if not wanted:
        return []
    pattern = token_pattern(wanted)
    own = frozenset(canonical(n) for n in own_names if n)
    findings: list[Finding] = []
    for rel in tree.swept():
        base = rel.rsplit("/", 1)[-1]
        lowered = base.lower()
        if _CHANGELOG.match(base) or (owned_only and _third_party_path(rel)):
            continue
        data = tree.read(rel)
        if data is None or b"\0" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        for match in pattern.finditer(text):
            if not token_leads_cleanly(text, match.start()):
                continue
            line = _line_text(text, match.start())
            if any(rule.covers(rel, line) for rule in excludes):
                continue
            if lowered in ("yarn.lock", "pnpm-lock.yaml"):
                excuse, internal = _entry_lock_context(text, match.start(), own)
            elif lowered.endswith(".toml") or lowered in ("uv.lock", "cargo.lock", "poetry.lock"):
                excuse, internal = _toml_context(rel, text, match.start(), own)
            elif lowered.endswith(".json"):
                excuse, internal = _json_context(rel, text, match.start(), own)
            elif _REQUIREMENTS.match(base):
                excuse, internal = _requirements_context(text, match.start(), own)
            else:
                excuse = internal = None
            if excuse is not None:
                continue
            if owned_only and internal is None and not _ours(text, match.start(), own):
                continue
            context, hint = _hint(rel, internal, lowered)
            findings.append(Finding(rel, _line_of(text, match.start()), match.group(0), context, hint, line[:160]))
    return sorted(findings, key=lambda f: (f.path, f.line, f.version))
