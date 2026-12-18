"""Find the one source of truth and every place that mirrors it, as byte spans inside files.

Mirrors come from project metadata (the name, the lock files, the workspace members), never from a text search of the tree.
The only text matching is a declared ``template`` (see :func:`_declared`) and the Dockerfile pin of the project's own package.
"""

from __future__ import annotations

import ast
import fnmatch
import json
import re
from dataclasses import dataclass
from typing import Any

from autoversioner import jsontext, tomltext
from autoversioner.errors import AutoversionerError
from autoversioner.model import Place, Project
from autoversioner.sweep import Exclude, parse_excludes
from autoversioner.tree import Tree, clean_relative, join
from autoversioner.version import TOKEN_AFTER as _AFTER
from autoversioner.version import TOKEN_BEFORE as _BEFORE
from autoversioner.version import same_version

_VERSION_RE = r"\d+\.\d+\.\d+(?:[.-]dev\d+)?"
_NORMALISE = re.compile(r"[-_.]+")
_DOCKERFILE = re.compile(r"(^|/)(Dockerfile(\..+)?|[^/]+\.[Dd]ockerfile|Containerfile)$")
_HEADING_VERSION = re.compile(r"^##[ \t]+\[?v?(" + _VERSION_RE + r")\]?", re.MULTILINE)
_HEADING_UNRELEASED = re.compile(r"^##[ \t]+\[?unreleased\]?[^\r\n]*", re.MULTILINE | re.IGNORECASE)


def canonical(name: str) -> str:
    return _NORMALISE.sub("-", name).lower()


@dataclass(frozen=True)
class Slot:
    """One editable location: the span ``[start, end)`` of ``path``. ``mode`` is ``value`` or ``changelog``."""

    path: str
    kind: str
    role: str
    start: int
    end: int
    found: str
    line: int
    style: str = "pep440"  # how the new version is spelled here
    mode: str = "value"
    reason: str = ""


@dataclass
class Inspection:
    project: Project
    slots: list[Slot]
    problems: list[str]  # detection-time findings that make a repository inconsistent
    own_names: frozenset[str] = frozenset()  # every package this repository publishes
    excludes: tuple[Exclude, ...] = ()  # declared reasons to leave an older version where it is


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# ---------------------------------------------------------------------------------------------------------------- toml


class _Toml:
    """A parsed TOML file with its scanned spans."""

    def __init__(self, tree: Tree, path: str) -> None:
        text = tree.text(path)
        assert text is not None
        self.path, self.text = path, text
        self.data = tomltext.validate(text, path)
        self.tables, self.entries = tomltext.scan(text)

    def entry(self, *key: str, array_index: int | None = None) -> tomltext.Entry | None:
        hits = [e for e in self.entries if e.full_key == key and (array_index is None or (e.table and e.table.index == array_index))]
        return hits[0] if hits else None

    def version_slot(self, key: tuple[str, ...], kind: str, role: str, style: str, array_index: int | None = None) -> Slot | None:
        entry = self.entry(*key, array_index=array_index)
        if entry is None:
            return None
        value = tomltext.string_value(self.text, entry)
        if value is None:
            return None
        start, end, found = value
        return Slot(self.path, kind, role, start, end, found, entry.line, style)


def _read_toml(tree: Tree, path: str) -> _Toml | None:
    return _Toml(tree, path) if tree.exists(path) else None


# ------------------------------------------------------------------------------------------------------------- python


def _attr_source(tree: Tree, py: _Toml) -> Slot:
    dyn = py.data.get("tool", {}).get("setuptools", {}).get("dynamic", {}).get("version")
    if not isinstance(dyn, dict) or not ("attr" in dyn or "file" in dyn):
        raise AutoversionerError("no-source", "pyproject.toml marks the version dynamic but [tool.setuptools.dynamic] has no attr or file", py.path)
    if "file" in dyn:
        target = dyn["file"][0] if isinstance(dyn["file"], list) else dyn["file"]
        rel = clean_relative(str(target))
        text = tree.text(rel)
        if text is None:
            raise AutoversionerError("no-source", f"the dynamic version file {rel} does not exist", py.path)
        stripped = text.strip()
        if not stripped or "\n" in stripped:
            raise AutoversionerError("malformed", "a version file must hold one line", rel)
        start = text.index(stripped)
        return Slot(rel, "version-file", "source", start, start + len(stripped), stripped, 1)
    module, _, name = str(dyn["attr"]).rpartition(".")
    setuptools = py.data.get("tool", {}).get("setuptools", {})
    roots = [""]
    package_dir = setuptools.get("package-dir", {})
    if isinstance(package_dir, dict) and "" in package_dir:
        roots.insert(0, str(package_dir[""]).strip("/"))
    where = setuptools.get("packages", {}).get("find", {}).get("where", []) if isinstance(setuptools.get("packages"), dict) else []
    roots = [str(w).strip("/") for w in where if w not in (".", "")] + roots
    for root in roots:
        base = join(root, module.replace(".", "/"))
        for candidate in (f"{base}.py", f"{base}/__init__.py"):
            text = tree.text(candidate)
            if text is not None:
                return _assignment_slot(candidate, text, name)
    raise AutoversionerError("no-source", f"the dynamic version attribute {dyn['attr']} was not found in a module", py.path)


def _assignment_slot(path: str, text: str, name: str) -> Slot:
    try:
        module = ast.parse(text.removeprefix("\ufeff"))
    except SyntaxError as exc:
        raise AutoversionerError("malformed", f"invalid Python: {exc.msg}", path) from exc
    starts = [0] + [m.end() for m in re.finditer(r"\r\n|\r|\n", text)]
    for node in module.body:
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        if not (isinstance(target, ast.Name) and target.id == name):
            continue
        if not (isinstance(value, ast.Constant) and isinstance(value.value, str) and value.end_lineno == value.lineno):
            raise AutoversionerError("no-source", f"{name} is not a plain string literal", path)
        bom = 1 if text.startswith("\ufeff") else 0
        line = text[starts[value.lineno - 1] :].split("\n", 1)[0]
        begin = starts[value.lineno - 1] + len(line.encode("utf-8")[: value.col_offset].decode("utf-8", "ignore")) + (bom if value.lineno == 1 else 0)
        end = starts[value.lineno - 1] + len(line.encode("utf-8")[: value.end_col_offset].decode("utf-8", "ignore")) + (bom if value.lineno == 1 else 0)
        literal = text[begin:end]
        if len(literal) < 2 or literal[0] not in "\"'" or literal[-1] != literal[0] or literal[:3] == literal[0] * 3:
            raise AutoversionerError("no-source", f"{name} must be a single-quoted or double-quoted literal", path)
        return Slot(path, "python-attr", "source", begin + 1, end - 1, value.value, node.lineno)
    raise AutoversionerError("no-source", f"{name} is not assigned in this module", path)


def _uv_lock_slot(tree: Tree, base: str, name: str) -> Slot | None:
    path = join(base, "uv.lock")
    lock = _read_toml(tree, path)
    if lock is None:
        return None
    wanted = canonical(name)
    for table in lock.tables:
        if table.path != ("package",) or not table.is_array:
            continue
        entries = {e.key: e for e in lock.entries if e.table is table}
        name_entry = entries.get(("name",))
        source_entry = entries.get(("source",))
        if name_entry is None or source_entry is None:
            continue
        got = tomltext.string_value(lock.text, name_entry)
        raw_source = lock.text[source_entry.start : source_entry.end]
        if got is None or canonical(got[2]) != wanted or not re.search(r"\b(editable|virtual)\s*=\s*\"\.\"", raw_source):
            continue
        version = entries.get(("version",))
        if version is None:
            return None
        value = tomltext.string_value(lock.text, version)
        if value is None:
            return None
        return Slot(path, "uv-lock", "mirror", value[0], value[1], value[2], version.line)
    return None


def _dockerfile_slots(tree: Tree, name: str) -> list[Slot]:
    parts = [re.escape(p) for p in _NORMALISE.split(name) if p]
    pattern = re.compile(r"(?<![\w.-])" + r"[-_.]+".join(parts) + r"(?:\[[^\]]*\])?==(" + _VERSION_RE + ")" + _AFTER, re.IGNORECASE)
    slots: list[Slot] = []
    for rel in tree.files():
        if rel.count("/") > 3 or not _DOCKERFILE.search(rel):
            continue
        text = tree.text(rel)
        for match in pattern.finditer(text or ""):
            slots.append(Slot(rel, "dockerfile-pin", "mirror", match.start(1), match.end(1), match.group(1), _line_of(text or "", match.start(1))))
    return slots


def _changelog_slot(tree: Tree, base: str) -> Slot | None:
    path = join(base, "CHANGELOG.md")
    text = tree.text(path)
    if text is None:
        return None
    unreleased = _HEADING_UNRELEASED.search(text)
    top = _HEADING_VERSION.search(text)
    if unreleased is None and top is None:
        return None
    found = top.group(1) if top else ""
    where = top if top else unreleased
    assert where is not None
    pos = unreleased.end() if unreleased else where.start()
    return Slot(path, "changelog", "mirror", pos, pos, found, _line_of(text, where.start()), mode="changelog")


# ----------------------------------------------------------------------------------------------------------------- npm


def _package_json(tree: Tree, base: str, role: str) -> tuple[list[Slot], dict[str, Any] | None]:
    path = join(base, "package.json")
    text = tree.text(path)
    if text is None:
        return [], None
    found = jsontext.strings(text, path)
    data = json.loads(text.removeprefix("\ufeff"))
    if not isinstance(data, dict):
        raise AutoversionerError("malformed", "package.json must hold an object", path)
    slots = [Slot(path, "package-json", role, s.start, s.end, s.value, s.line, "semver") for s in found if s.path == ("version",)]
    lock_path = join(base, "package-lock.json")
    lock_text = tree.text(lock_path)
    if lock_text is not None and slots:
        lock = jsontext.strings(lock_text, lock_path)
        lock_data = json.loads(lock_text.removeprefix("\ufeff"))
        if isinstance(lock_data, dict) and lock_data.get("name", data.get("name")) == data.get("name"):
            slots += [Slot(lock_path, "package-lock", "mirror", s.start, s.end, s.value, s.line, "semver") for s in lock if s.path in (("version",), ("packages", "", "version"))]
    return slots, data


# --------------------------------------------------------------------------------------------------------------- cargo


def _cargo(tree: Tree, base: str, role: str, notes: list[str], names: set[str] | None = None) -> tuple[list[Slot], str | None, dict[str, Any] | None]:
    """Version slots of a Cargo project rooted at ``base``: manifests, workspace members, intra-workspace deps, Cargo.lock."""
    path = join(base, "Cargo.toml")
    root = _read_toml(tree, path)
    if root is None:
        return [], None, None
    slots: list[Slot] = []
    members: dict[str, str] = {}  # crate name -> manifest path (managed members)
    workspace = root.data.get("workspace")
    package = root.data.get("package")
    name: str | None = package.get("name") if isinstance(package, dict) else None
    shared = isinstance(workspace, dict) and isinstance(workspace.get("package"), dict) and "version" in workspace["package"]
    if shared:
        slot = root.version_slot(("workspace", "package", "version"), "cargo-toml", role, "semver")
        if slot:
            slots.append(slot)
    if isinstance(package, dict) and isinstance(package.get("version"), str):
        slot = root.version_slot(("package", "version"), "cargo-toml", role if not shared else "mirror", "semver")
        if slot:
            slots.append(slot)
        members[str(package["name"])] = path
    manifests: list[tuple[str, _Toml]] = [(path, root)]
    own = slots[0].found if slots else None
    independent: list[str] = []
    if isinstance(workspace, dict):
        patterns = [str(m) for m in workspace.get("members", [])]
        excluded = [str(m) for m in workspace.get("exclude", [])]
        for rel in tree.files():
            directory, _, filename = rel.rpartition("/")
            if filename != "Cargo.toml" or not directory or not directory.startswith(base + "/" if base else ""):
                continue
            local = directory[len(base) + 1 :] if base else directory
            if any(fnmatch.fnmatch(local, p) for p in patterns) and not any(fnmatch.fnmatch(local, p) for p in excluded):
                member = _read_toml(tree, rel)
                assert member is not None
                manifests.append((rel, member))
                pkg = member.data.get("package", {})
                inherit = isinstance(pkg.get("version"), dict) and pkg["version"].get("workspace") is True
                if inherit:
                    members[str(pkg["name"])] = rel
                elif isinstance(pkg.get("version"), str) and own is not None and pkg["version"] != own:
                    independent.append(rel)
                elif isinstance(pkg.get("version"), str):
                    slot = member.version_slot(("package", "version"), "cargo-toml", "mirror", "semver")
                    if slot:
                        slots.append(slot)
                        members[str(pkg["name"])] = rel
    if independent:
        notes.append(f"{len(independent)} workspace member(s) keep their own version and are not managed (for example {independent[0]}); declare one with [[manifest]] to manage it")
    # path dependencies on a member carry their own version string
    dep_tables = ("dependencies", "dev-dependencies", "build-dependencies")
    for manifest_path, manifest in manifests:
        for entry in manifest.entries:
            key = entry.full_key
            at = next((i for i, part in enumerate(key) if part in dep_tables), None)
            if at is None or len(key) <= at + 1 or key[at + 1] not in members:
                continue
            rest = key[at + 2 :]
            raw = manifest.text[entry.start : entry.end]
            if not rest and raw.startswith("{") and re.search(r"\bpath\s*=", raw):
                inner = re.search(r"\bversion\s*=\s*([\"'])(" + _VERSION_RE + r")\1", raw)
                if inner:
                    start = entry.start + inner.start(2)
                    slots.append(Slot(manifest_path, "cargo-toml", "mirror", start, start + len(inner.group(2)), inner.group(2), entry.line, "semver"))
            elif rest == ("version",) and any(e.table is entry.table and e.key == ("path",) for e in manifest.entries):
                value = tomltext.string_value(manifest.text, entry)
                if value and re.fullmatch(_VERSION_RE, value[2]):
                    slots.append(Slot(manifest_path, "cargo-toml", "mirror", value[0], value[1], value[2], entry.line, "semver"))
    if names is not None:
        names.update(members)
    lock_path = join(base, "Cargo.lock")
    lock = _read_toml(tree, lock_path)
    if lock is not None and members:
        for table in lock.tables:
            if table.path != ("package",) or not table.is_array:
                continue
            entries = {e.key: e for e in lock.entries if e.table is table}
            if ("source",) in entries or ("name",) not in entries or ("version",) not in entries:
                continue
            got = tomltext.string_value(lock.text, entries[("name",)])
            ver = tomltext.string_value(lock.text, entries[("version",)])
            if got and ver and got[2] in members:
                slots.append(Slot(lock_path, "cargo-lock", "mirror", ver[0], ver[1], ver[2], entries[("version",)].line, "semver"))
    return slots, name, root.data


# ------------------------------------------------------------------------------------------------------------ declared


def _config(py: _Toml | None, pkg_json: dict[str, Any] | None, cargo: dict[str, Any] | None, source_kind: str) -> dict[str, Any]:
    cfg: Any = None
    if source_kind.startswith(("pyproject", "setuptools")) and py is not None:
        cfg = py.data.get("tool", {}).get("autoversioner")
    elif source_kind == "package-json" and pkg_json is not None:
        cfg = pkg_json.get("autoversioner")
    elif cargo is not None:
        cfg = (cargo.get("workspace", {}).get("metadata", {}) or {}).get("autoversioner") or (cargo.get("package", {}).get("metadata", {}) or {}).get("autoversioner")
    if cfg is None:
        return {}
    if not isinstance(cfg, dict):
        raise AutoversionerError("malformed", "the autoversioner configuration must be a table")
    return cfg


_TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: \S.*$")
DEFAULT_TRAILERS = ("Spec: none (release bump made by autoversioner)",)


def _trailers(cfg: dict[str, Any]) -> tuple[str, ...]:
    """The commit's trailer lines from ``[commit] trailers``: ``Key: value`` each, in one paragraph. Absent means the default Spec line."""
    commit = cfg.get("commit", {})
    if not isinstance(commit, dict):
        raise AutoversionerError("malformed", "the commit configuration must be a table")
    lines = commit.get("trailers", list(DEFAULT_TRAILERS))
    if not isinstance(lines, list) or not all(isinstance(line, str) and _TRAILER.match(line) for line in lines):
        raise AutoversionerError("malformed", "commit trailers must be a list of 'Key: value' lines")
    return tuple(lines)


def _glob(pattern: str) -> re.Pattern[str]:
    """``*`` stays inside one path segment, ``**/`` crosses segments, ``?`` is one character."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def _declared(tree: Tree, cfg: dict[str, Any]) -> list[Slot]:
    """Declared extra places: a ``path`` or a ``glob``, a ``template`` holding ``{version}`` once, and a ``reason``.

    Each file must match the template exactly ``count`` times (default one): a skill file that lost its line is a refusal,
    not a silent skip.
    """
    slots: list[Slot] = []
    for item in cfg.get("extra", []):
        if not isinstance(item, dict) or not str(item.get("reason", "")).strip():
            raise AutoversionerError("malformed", "every declared extra place needs a non-empty reason")
        template = str(item.get("template", ""))
        if template.count("{version}") != 1:
            raise AutoversionerError("malformed", "a declared template must contain {version} exactly once")
        if ("path" in item) == ("glob" in item):
            raise AutoversionerError("malformed", "a declared extra place names exactly one of path and glob")
        if "path" in item:
            targets = [clean_relative(str(item["path"]))]
        else:
            pattern = _glob(clean_relative(str(item["glob"])))
            targets = [rel for rel in tree.files() if pattern.match(rel)]
            if not targets:
                raise AutoversionerError("malformed", f"the glob {item['glob']!r} matches no file")
        expected = int(item.get("count", 1))
        head, tail = template.split("{version}")
        matcher = re.compile(re.escape(head) + _BEFORE + "(" + _VERSION_RE + ")" + (re.escape(tail) if tail else _AFTER))
        for rel in targets:
            text = tree.text(rel)
            if text is None:
                raise AutoversionerError("malformed", "a declared place names a file that does not exist", rel)
            found = list(matcher.finditer(text))
            if len(found) != expected:
                raise AutoversionerError("malformed", f"the template matches {len(found)} time(s), the declaration says {expected}", rel)
            for match in found:
                slots.append(
                    Slot(
                        rel,
                        "declared",
                        "extra",
                        match.start(1),
                        match.end(1),
                        match.group(1),
                        _line_of(text, match.start(1)),
                        reason=str(item["reason"]),
                    )
                )
    return slots


def _declared_manifests(tree: Tree, cfg: dict[str, Any], notes: list[str], names: set[str]) -> list[Slot]:
    slots: list[Slot] = []
    for item in cfg.get("manifest", []):
        if not isinstance(item, dict) or not str(item.get("reason", "")).strip():
            raise AutoversionerError("malformed", "every declared manifest needs a non-empty reason")
        rel = clean_relative(str(item.get("path", "")))
        base, _, filename = rel.rpartition("/")
        if filename == "Cargo.toml":
            found, _, _ = _cargo(tree, base, "mirror", notes, names)
        elif filename == "package.json":
            found, data = _package_json(tree, base, "mirror")
            if data and isinstance(data.get("name"), str):
                names.add(data["name"])
        elif filename == "pyproject.toml":
            py = _read_toml(tree, rel)
            slot = py.version_slot(("project", "version"), "pyproject", "mirror", "pep440") if py else None
            found = [slot] if slot else []
            name = py.data.get("project", {}).get("name") if py else None
            if name:
                names.add(str(name))
            lock = _uv_lock_slot(tree, base, str(name)) if name else None
            if lock:
                found.append(lock)
        else:
            raise AutoversionerError("malformed", "a declared manifest is a Cargo.toml, package.json or pyproject.toml", rel)
        if not found:
            raise AutoversionerError("malformed", "the declared manifest has no static version", rel)
        slots += [Slot(**{**s.__dict__, "reason": str(item["reason"])}) for s in found]
    return slots


# -------------------------------------------------------------------------------------------------------------- detect


def _static_version(tree: Tree, rel: str) -> str | None:
    """The static version a nested manifest declares; ``None`` when it has none or cannot be read."""
    try:
        text = tree.text(rel) or ""
        if rel.endswith(".json"):
            value = json.loads(text.removeprefix("\ufeff")).get("version")
        else:
            data = tomltext.validate(text, rel)
            value = (data.get("project") or data.get("package") or {}).get("version")
        return value if isinstance(value, str) else None
    except (AutoversionerError, ValueError, AttributeError):
        return None


def inspect(tree: Tree, root_label: str = ".") -> Inspection:
    notes: list[str] = []
    py = _read_toml(tree, "pyproject.toml")
    source: Slot | None = None
    source_kind = ""
    name: str | None = None
    ecosystem = ""
    maturin = False
    project_table = py.data.get("project") if py else None
    if py and isinstance(project_table, dict):
        raw_name = project_table.get("name")
        name = str(raw_name) if raw_name else None
        dynamic = project_table.get("dynamic", [])
        static = project_table.get("version")
        if isinstance(static, str) and "version" in dynamic:
            raise AutoversionerError("ambiguous", "pyproject.toml has a static version and also lists version as dynamic", "pyproject.toml")
        if isinstance(static, str):
            source = py.version_slot(("project", "version"), "pyproject", "source", "pep440")
            source_kind, ecosystem = "pyproject-static", "python"
        elif "version" in dynamic and "maturin" in py.data.get("tool", {}) and "setuptools" not in py.data.get("tool", {}):
            maturin = True
        elif "version" in dynamic:
            source = _attr_source(tree, py)
            source_kind = "setuptools-file" if source.kind == "version-file" else "setuptools-attr"
            ecosystem = "python"
    npm_slots, npm_data = _package_json(tree, "", "mirror")
    own_names: set[str] = {name} if name else set()
    cargo_slots, cargo_name, cargo_data = _cargo(tree, "", "mirror", notes, own_names)
    if source is None:
        if npm_slots:
            source = Slot(**{**npm_slots[0].__dict__, "role": "source"})
            npm_slots[0] = source
            source_kind, ecosystem = "package-json", "npm"
            name = npm_data.get("name") if npm_data else None
        elif cargo_slots:
            source = Slot(**{**cargo_slots[0].__dict__, "role": "source"})
            cargo_slots[0] = source
            workspace = bool(cargo_data and "workspace" in cargo_data and "version" in cargo_data.get("workspace", {}).get("package", {}))
            source_kind, ecosystem = ("cargo-workspace" if workspace else "cargo-package"), "cargo"
            name = cargo_name
            if maturin:
                ecosystem, name = "python", str((project_table or {}).get("name") or cargo_name)
    if source is None:
        raise AutoversionerError("no-source", "no static or setuptools-dynamic version found in pyproject.toml, package.json or Cargo.toml")
    slots = [source]
    if ecosystem == "python":
        if name:
            lock = _uv_lock_slot(tree, "", name)
            if lock:
                slots.append(lock)
            slots += _dockerfile_slots(tree, name)
        slots += npm_slots + cargo_slots
    elif ecosystem == "npm":
        slots += [s for s in npm_slots if s is not source]
        slots += cargo_slots
    else:
        slots += [s for s in cargo_slots if s is not source]
        slots += npm_slots
    cfg = _config(py, npm_data, cargo_data, source_kind)
    if npm_data and isinstance(npm_data.get("name"), str):
        own_names.add(npm_data["name"])
    own_names.add(name or "")
    slots += _declared_manifests(tree, cfg, notes, own_names)
    slots += _declared(tree, cfg)
    changelog = _changelog_slot(tree, "") if cfg.get("changelog", True) is not False else None
    if changelog:
        slots.append(changelog)
    # keep the first occurrence of a span
    seen: set[tuple[str, int, str]] = set()
    unique: list[Slot] = []
    for slot in slots:
        key = (slot.path, slot.start, slot.mode)
        if key not in seen:
            seen.add(key)
            unique.append(slot)
    prefix = str(cfg.get("tag-prefix", "v"))
    trailers = _trailers(cfg)
    places: dict[tuple[str, str, str], list[Slot]] = {}
    for slot in unique:
        places.setdefault((slot.path, slot.kind, slot.role), []).append(slot)

    def place_of(slot: Slot) -> Place:
        group = places[(slot.path, slot.kind, slot.role)]
        return Place(slot.path, slot.kind, slot.role, slot.reason, len(group))

    seen_places: set[tuple[str, str, str]] = set()
    mirrors: list[Place] = []
    extras: list[Place] = []
    for slot in unique[1:]:
        place_key = (slot.path, slot.kind, slot.role)
        if place_key in seen_places:
            continue
        seen_places.add(place_key)
        (extras if slot.role == "extra" else mirrors).append(place_of(slot))
    managed = {slot.path for slot in unique}
    for rel in tree.files():
        base, _, filename = rel.rpartition("/")
        if base and filename in ("package.json", "Cargo.toml", "pyproject.toml") and rel not in managed:
            if _static_version(tree, rel) == source.found and len(notes) < 5:
                notes.append(f"{rel} carries the same version but is not managed; declare it under manifest to version it")
    project = Project(
        root=root_label,
        name=name,
        ecosystem=ecosystem,
        source_kind=source_kind,
        version=source.found,
        source=place_of(source),
        mirrors=tuple(mirrors),
        extras=tuple(extras),
        notes=tuple(notes),
        tag_prefix=prefix,
        trailers=trailers,
    )
    problems: list[str] = []
    for slot in unique[1:]:
        if slot.mode == "changelog":
            continue  # a heading for the next release may be written before the bump; never a drift
        elif not same_version(slot.found, source.found):
            problems.append(f"{slot.path}: {slot.kind} says {slot.found}, the source says {source.found}")
    return Inspection(project, unique, problems, frozenset(n for n in own_names if n), parse_excludes(tree, cfg, _glob))
