"""Read-only: every place a repository names one dependency, with its specifier and resolved version.

Covers ``pyproject.toml``, ``uv.lock``, ``requirements*.txt`` and ``constraints*.txt``, ``Cargo.toml`` and ``Cargo.lock``,
``package.json`` and ``package-lock.json``, Dockerfiles, workflow files and image pins in deployment manifests.
Nothing is written. :func:`admits` and :func:`new_spec` are the specifier arithmetic a propagation needs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autoversioner import jsontext, tomltext
from autoversioner.detect import canonical
from autoversioner.errors import AutoversionerError
from autoversioner.model import as_dict
from autoversioner.ranges import contract_range
from autoversioner.tree import DiskTree, Tree
from autoversioner.version import Version

SKIPPED_SEGMENTS = frozenset({"tests", "test", "fixtures", "node_modules", ".venv", "build", "docs", "vendor"})
MAX_FILE_BYTES = 8 * 1024 * 1024
_PIN_KINDS = frozenset({"uv-lock", "cargo-lock", "package-lock", "image-pin"})
_REQ = re.compile(r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>\(?[<>=!~][^;#]*?\)?)?\s*(?:;.*)?$")
_TOKEN = re.compile(r"""(?<![\w./=-])(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?P<extras>\[[^\]\s]*\])?(?P<spec>(?:==|>=|<=|~=|!=|<|>)[^\s"'\\;|&]+)""")
_IMAGE = re.compile(r"""(?:image:\s*|FROM\s+(?:--\S+\s+)?)["']?(?P<img>[^\s"':@]+(?::\d+)?[^\s"':@]*):(?P<tag>v?\d+\.\d+\.\d+)(?:@sha256:[0-9a-f]{64})?""")


@dataclass(frozen=True)
class Reference:
    """One reference. ``specifier`` is empty for a lock entry; ``resolved`` is the exact version when the place fixes one."""

    file: str
    line: int
    kind: str
    ecosystem: str
    package: str
    location: str
    specifier: str = ""
    resolved: str | None = None

    @property
    def pinned(self) -> bool:
        return self.kind in _PIN_KINDS

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


def _pin(spec: str) -> str | None:
    match = re.fullmatch(r"\s*===?\s*(\d[\w.+-]*)\s*", spec)
    return match.group(1) if match else None


def _kind(rel: str) -> str | None:
    parts = rel.split("/")
    if SKIPPED_SEGMENTS & set(parts[:-1]):
        return None
    base = parts[-1]
    simple = {
        "pyproject.toml": "pyproject",
        "uv.lock": "uv-lock",
        "Cargo.toml": "cargo-toml",
        "Cargo.lock": "cargo-lock",
        "package.json": "package-json",
        "package-lock.json": "package-lock",
    }
    if base in simple:
        return simple[base]
    if re.fullmatch(r"(requirements|constraints)[\w.-]*\.txt", base):
        return "requirements"
    if base.startswith("Dockerfile") or base.endswith((".dockerfile", ".Dockerfile")):
        return "dockerfile"
    if base.endswith((".yml", ".yaml")):
        return "workflow" if rel.startswith(".github/workflows/") else "manifest"
    return None


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _python_requirement(text: str, rel: str, start: int, end: int, dep: str, location: str, out: list[Reference]) -> None:
    match = _REQ.match(text[start:end])
    if match and canonical(match["name"]) == dep:
        spec = (match["spec"] or "").strip()
        out.append(
            Reference(
                rel,
                _line(text, start),
                "pyproject" if rel.endswith(".toml") else "requirements",
                "python",
                match["name"],
                location,
                spec,
                _pin(spec),
            )
        )


def _pyproject(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    tomltext.validate(text, rel)
    _, entries = tomltext.scan(text)
    for entry in entries:
        key = entry.full_key
        location = None
        if key == ("project", "dependencies"):
            location = "project.dependencies"
        elif key == ("build-system", "requires"):
            location = "build-system.requires"
        elif len(key) == 3 and key[:2] == ("project", "optional-dependencies"):
            location = f"project.optional-dependencies.{key[2]}"
        elif len(key) == 2 and key[0] == "dependency-groups":
            location = f"dependency-groups.{key[1]}"
        elif key[:2] == ("tool", "uv") and len(key) == 3 and key[2] in ("override-dependencies", "constraint-dependencies", "dev-dependencies"):
            location = ".".join(key)
        if location:
            for start, end, _ in tomltext.array_strings(text, entry):
                _python_requirement(text, rel, start, end, dep, location, out)


def _uv_lock(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    tomltext.validate(text, rel)
    tables, entries = tomltext.scan(text)
    for table in tables:
        if table.path != ("package",) or not table.is_array:
            continue
        own = {e.key: e for e in entries if e.table is table}
        name = tomltext.string_value(text, own[("name",)]) if ("name",) in own else None
        ver = tomltext.string_value(text, own[("version",)]) if ("version",) in own else None
        if name and ver and canonical(name[2]) == dep:
            out.append(Reference(rel, own[("version",)].line, "uv-lock", "python", name[2], "package", "", ver[2]))


def _requirements(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    pos = 0
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip("\r\n")
        stripped = body.split(" #", 1)[0]
        if stripped.strip() and not stripped.lstrip().startswith(("#", "-", "git+", "http")):
            _python_requirement(text, rel, pos, pos + len(stripped), dep, "requirements", out)
        pos += len(raw)


def _cargo_toml(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    tomltext.validate(text, rel)
    _, entries = tomltext.scan(text)
    tables = ("dependencies", "dev-dependencies", "build-dependencies")
    for entry in entries:
        key = entry.full_key
        at = next((i for i, part in enumerate(key) if part in tables), None)
        if at is None or len(key) <= at + 1 or key[at + 1] != dep:
            continue
        rest, raw = key[at + 2 :], text[entry.start : entry.end]
        spec = None
        if not rest:
            if raw[:1] in "\"'":
                spec = raw[1:-1]
            elif raw.startswith("{"):
                inner = re.search(r"\bversion\s*=\s*([\"'])([^\"']*)\1", raw)
                spec = inner.group(2) if inner else ""
        elif rest == ("version",):
            value = tomltext.string_value(text, entry)
            spec = value[2] if value else None
        if spec is not None:
            out.append(Reference(rel, entry.line, "cargo-toml", "rust", dep, ".".join(key[: at + 1]), spec, _pin(spec.lstrip("="))))


def _cargo_lock(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    tables, entries = tomltext.scan(text)
    for table in tables:
        if table.path != ("package",) or not table.is_array:
            continue
        own = {e.key: e for e in entries if e.table is table}
        name = tomltext.string_value(text, own[("name",)]) if ("name",) in own else None
        ver = tomltext.string_value(text, own[("version",)]) if ("version",) in own else None
        if name and ver and name[2] == dep:
            out.append(Reference(rel, own[("version",)].line, "cargo-lock", "rust", dep, "package", "", ver[2]))


def _package_json(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    for item in jsontext.strings(text, rel):
        if len(item.path) == 2 and item.path[1] == dep and item.path[0] in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
            out.append(
                Reference(
                    rel,
                    item.line,
                    "package-json",
                    "node",
                    dep,
                    str(item.path[0]),
                    item.value,
                    item.value if re.fullmatch(r"\d[\w.+-]*", item.value) else None,
                )
            )


def _package_lock(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    for item in jsontext.strings(text, rel):
        p = item.path
        if (len(p) == 3 and p[0] == "packages" and p[2] == "version" and str(p[1]).split("node_modules/")[-1] == dep) or (
            len(p) == 3 and p[0] == "dependencies" and p[1] == dep and p[2] == "version"
        ):
            out.append(Reference(rel, item.line, "package-lock", "node", dep, str(p[0]), "", item.value))


def _tokens(rel: str, kind: str, text: str, dep: str, out: list[Reference]) -> None:
    for match in _TOKEN.finditer(text):
        if canonical(match["name"]) == dep:
            spec = match["spec"]
            out.append(Reference(rel, _line(text, match.start()), kind, "python", match["name"], kind, spec, _pin(spec)))


def _images(rel: str, text: str, dep: str, out: list[Reference]) -> None:
    for match in _IMAGE.finditer(text):
        if match["img"].rsplit("/", 1)[-1] == dep:
            out.append(Reference(rel, _line(text, match.start()), "image-pin", "image", dep, "image", "", match["tag"].lstrip("v")))


def references(root: str | Path | Tree, dependency: str) -> tuple[Reference, ...]:
    """Every reference to ``dependency`` in the repository, in file then line order. Read-only."""
    tree = root if isinstance(root, Tree) else DiskTree(root)
    dep = canonical(dependency)
    out: list[Reference] = []
    for rel in tree.files():
        kind = _kind(rel)
        if kind is None or rel.count("/") > 4:
            continue
        data = tree.read(rel)
        if data is None or len(data) > MAX_FILE_BYTES:
            continue
        text = tree.text(rel) or ""
        if kind == "pyproject":
            _pyproject(rel, text, dep, out)
        elif kind == "uv-lock":
            _uv_lock(rel, text, dep, out)
        elif kind == "requirements":
            _requirements(rel, text, dep, out)
        elif kind == "cargo-toml":
            _cargo_toml(rel, text, dependency, out)
        elif kind == "cargo-lock":
            _cargo_lock(rel, text, dependency, out)
        elif kind == "package-json":
            _package_json(rel, text, dependency, out)
        elif kind == "package-lock":
            _package_lock(rel, text, dependency, out)
        else:
            if kind in ("dockerfile", "workflow"):
                _tokens(rel, kind, text, dep, out)
            if kind in ("dockerfile", "manifest"):
                _images(rel, text, dependency, out)
    return tuple(sorted(out, key=lambda r: (r.file, r.line, r.location)))


# ------------------------------------------------------------------------------------------------ specifier arithmetic
def _nums(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text.split("+")[0])[:3]) or (0,)


def _pad(nums: tuple[int, ...]) -> tuple[int, int, int]:
    return ((*nums, 0, 0, 0))[:3]  # type: ignore[return-value]


def _clause(op: str, bound: str, version: tuple[int, int, int], ecosystem: str) -> bool:
    raw = bound.split(".")
    wild = next((i for i, p in enumerate(raw) if p in ("*", "x", "X")), None)
    nums = _nums(".".join(raw[:wild]) if wild is not None else bound)
    low = _pad(nums)
    if wild is not None:
        op = "~" if raw[:wild] else ">="
    if op in ("==", "=", "==="):
        return version == low if wild is None else (version >= low and version < _tilde(nums))
    if op == "!=":
        return not (version == low if wild is None else (version >= low and version < _tilde(nums)))
    if op == ">=":
        return version >= low
    if op == ">":
        return version > low
    if op == "<=":
        return version <= low
    if op == "<":
        return version < low
    if op == "~=":
        return low <= version < (nums[0], nums[1] + 1, 0) if len(nums) == 3 else low <= version < (nums[0] + 1, 0, 0)
    if op in ("~", "~>"):
        return low <= version < _tilde(nums)
    if op == "^":
        return low <= version < _caret(nums)
    raise ValueError(f"unreadable operator {op!r}")


def _tilde(nums: tuple[int, ...]) -> tuple[int, int, int]:
    return (nums[0], nums[1] + 1, 0) if len(nums) > 1 else (nums[0] + 1, 0, 0)


def _caret(nums: tuple[int, ...]) -> tuple[int, int, int]:
    major, minor, patch = _pad(nums)
    if major or len(nums) == 1:
        return (major + 1, 0, 0)
    if minor or len(nums) == 2:
        return (0, minor + 1, 0)
    return (0, 0, patch + 1)


def admits(specifier: str, version: str, ecosystem: str = "python") -> bool:
    """Whether ``specifier`` admits ``version``. An empty or ``*`` specifier admits all. Raises ``malformed`` when unreadable.

    ``ecosystem``: ``python`` (PEP 440 operators), ``rust`` (bare version means caret), ``node`` (bare version means exact).
    Only the release segment is compared; a dev suffix does not change the answer.
    """
    spec = specifier.strip().strip("()")
    if spec in ("", "*", "latest"):
        return True
    default = {"python": "==", "rust": "^", "node": "="}.get(ecosystem)
    if default is None:
        raise AutoversionerError("malformed", f"unknown ecosystem {ecosystem!r}")
    target = _pad(_nums(version))
    clauses = [c.strip() for c in re.split(r",|\s+(?=[<>=^~!])", spec) if c.strip()]
    for clause in clauses:
        match = re.fullmatch(r"(===|==|!=|~=|~>|>=|<=|\^|~|>|<|=)?\s*v?([0-9][0-9A-Za-z.*+-]*)", clause)
        if match is None:
            raise AutoversionerError("malformed", f"unreadable requirement {specifier!r}")
        if not _clause(match.group(1) or default, match.group(2), target, ecosystem):
            return False
    return True


def new_spec(old: str, version: str, ecosystem: str = "python", ceiling: str | None = None, breaking: str | None = None) -> str:
    """The specifier a reference takes when it must move to ``version``: an exact pin stays exact, a range follows the contract."""
    text = old.strip()
    if text.startswith("==") or (ecosystem == "node" and text[:1].isdigit()):
        return f"=={version}" if ecosystem == "python" else version
    return contract_range(version, ceiling, ecosystem, breaking=breaking)


__all__ = ["Reference", "references", "admits", "new_spec", "Version"]
