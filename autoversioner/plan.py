"""check, plan, apply, bump: plan in memory, verify the result in memory, then write all or nothing."""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import os
import re
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

from autoversioner import git
from autoversioner.detect import Inspection, Slot, inspect
from autoversioner.errors import AutoversionerError
from autoversioner.model import Change, CheckReport, Edit, Finding, Place, PlaceState, Plan, Project, Receipt
from autoversioner.released import Released
from autoversioner.sweep import sweep
from autoversioner.tree import DiskTree, OverlayTree, Tree
from autoversioner.version import PARTS, Version, same_version


def _tree(root: str | Path | Tree) -> Tree:
    return root if isinstance(root, Tree) else DiskTree(root)


def _label(tree: Tree) -> str:
    return str(tree.root) if isinstance(tree, DiskTree) else "."


def detect(root: str | Path) -> Project:
    tree = _tree(root)
    return _with_root(inspect(tree).project, tree)


def _with_root(project: Project, tree: Tree) -> Project:
    from dataclasses import replace

    return replace(project, root=_label(tree))


def check(root: str | Path, *, released: Released | None = None, previous: Iterable[str] = (), tags: bool = True) -> CheckReport:
    """Do the places agree, and does no older version remain anywhere in the tree? Writes nothing.

    The older versions are the ``previous`` ones named by the caller and, with ``tags``, every lower version this
    repository has tagged. With ``released``, the version must also be higher than every release in it.
    """
    tree = _tree(root)
    found = inspect(tree)
    report = _report(found, released)
    named, tagged = _older_versions(tree, found, previous, tags)
    stale = sweep(tree, named, found.own_names, found.excludes)
    stale += sweep(tree, [v for v in tagged if v not in named], found.own_names, found.excludes, owned_only=True)
    stale.sort(key=lambda f: (f.path, f.line, f.version))
    if not stale:
        return report
    problems = {*report.problems, *(f"stale: {finding}" for finding in stale)}
    return CheckReport(False, report.version, report.places, tuple(sorted(problems)), tuple(stale))


def _older_versions(tree: Tree, found: Inspection, previous: Iterable[str], tags: bool) -> tuple[list[str], list[str]]:
    """``(named, tagged)``: the older versions the caller named, and those only this repository once tagged."""
    current = Version.parse(found.project.version)
    named = [str(Version.parse(v)) for v in previous]
    tagged = git.version_tags(tree.root, found.project.tag_prefix) if tags and isinstance(tree, DiskTree) else []

    def lower(values: Iterable[str]) -> list[str]:
        return sorted({v for v in values if (parsed := Version.try_parse(v)) is not None and parsed < current})

    return lower(named), lower(tagged)


def _unlisted(findings: list[Finding], old: str, new: Version) -> AutoversionerError:
    shown = "; ".join(str(f) for f in findings[:30]) + (f"; and {len(findings) - 30} more" if len(findings) > 30 else "")
    return AutoversionerError("unlisted", f"{len(findings)} occurrence(s) of {old} would stay after the bump to {new}: {shown}", findings[0].path, tuple(findings))


def _report(found: Inspection, released: Released | None = None) -> CheckReport:
    states: list[PlaceState] = []
    by_place: dict[tuple[str, str, str], list[Slot]] = {}
    for slot in found.slots:
        by_place.setdefault((slot.path, slot.kind, slot.role), []).append(slot)
    source = found.project.version
    problems = set(found.problems)
    if released is not None:
        refusal = released.refusal(source)
        if refusal is not None:
            problems.add(refusal.message)
    for (path, kind, role), slots in by_place.items():
        place = Place(path, kind, role, slots[0].reason, len(slots))
        if kind == "changelog":
            states.append(PlaceState(place, tuple(s.found for s in slots), True, ""))
            continue
        wrong = [s.found for s in slots if not same_version(s.found, source)]
        states.append(PlaceState(place, tuple(s.found for s in slots), not wrong, f"expected {source}, found {', '.join(wrong)}" if wrong else ""))
    return CheckReport(not problems, source, tuple(states), tuple(sorted(problems)))


def _target_version(old: Version, target: str, released: Released | None = None) -> tuple[Version, tuple[str, ...]]:
    """The new version, and a note when a released version moved the starting point."""
    if target in PARTS:
        top = released.highest() if released is not None else None
        start = old
        notes: tuple[str, ...] = ()
        if top is not None and Version.parse(top.version) > old:
            start = Version.parse(top.version)
            notes = (f"declared {old} is behind the released {top.version} ({top.source}); bumping from {top.version}",)
        return start.bump(target), notes
    new = Version.parse(target)
    if released is not None:
        refusal = released.refusal(new) if new != old else None
        if refusal is not None:
            raise refusal
    return new, ()


def _render(slot: Slot, new: Version) -> str:
    return new.render(slot.style)


def _changelog_text(text: str, slot: Slot, new: Version, date: str) -> str | None:
    """The text inserted after an ``Unreleased`` heading, or ``None`` when no release heading is due."""
    if new.dev is not None or slot.found and same_version(slot.found, str(new)):
        return None
    eol = "\r\n" if "\r\n" in text else "\n"
    return f"{eol}{eol}## [{new}] - {date}"


def _apply_slots(tree: Tree, slots: list[Slot], new: Version, date: str) -> tuple[dict[str, bytes], list[Edit]]:
    from autoversioner.detect import _HEADING_UNRELEASED

    by_path: dict[str, list[Slot]] = {}
    for slot in slots:
        by_path.setdefault(slot.path, []).append(slot)
    after: dict[str, bytes] = {}
    edits: list[Edit] = []
    for path in sorted(by_path):
        raw = tree.read(path)
        assert raw is not None
        text = raw.decode("utf-8")
        changes: list[Change] = []
        pieces: list[tuple[int, int, str]] = []
        for slot in by_path[path]:
            if slot.mode == "changelog":
                if _HEADING_UNRELEASED.search(text) is None:
                    continue
                insert = _changelog_text(text, slot, new, date)
                if insert is None:
                    continue
                pieces.append((slot.start, slot.start, insert))
                changes.append(Change("changelog", "[Unreleased]", f"[{new}] - {date}", slot.line))
                continue
            replacement = _render(slot, new)
            if text[slot.start : slot.end] == replacement:
                continue
            pieces.append((slot.start, slot.end, replacement))
            changes.append(Change(slot.kind, slot.found, replacement, slot.line))
        if not pieces:
            continue
        pieces.sort()
        for (_, end, _), (start, _, _) in zip(pieces, pieces[1:], strict=False):
            if start < end:
                raise AutoversionerError("malformed", "two places overlap", path)
        out = text
        for start, end, replacement in reversed(pieces):
            out = out[:start] + replacement + out[end:]
        data = out.encode("utf-8")
        after[path] = data
        edits.append(Edit(path, hashlib.sha256(raw).hexdigest(), data, tuple(changes)))
    return after, edits


def plan(root: str | Path, target: str, *, repair: bool = False, date: str | None = None, released: Released | None = None) -> Plan:
    tree = _tree(root)
    found = inspect(tree)
    project = _with_root(found.project, tree)
    old = Version.parse(project.version)
    if found.problems and not repair:
        raise AutoversionerError("drift", "the places disagree: " + "; ".join(sorted(found.problems)) + " (repair with an explicit version)")
    new, notes = _target_version(old, target, released)
    if new < old and not repair:
        raise AutoversionerError("downgrade", f"{new} is lower than the current {old}")
    day = date or datetime.datetime.now(datetime.UTC).date().isoformat()
    after, edits = _apply_slots(tree, found.slots, new, day)
    if edits:
        _verify(tree, after, new, project)
        older = {slot.found for slot in found.slots if slot.mode == "value"} | {str(old)}
        older = {v for v in older if not same_version(v, str(new))}
        left = sweep(OverlayTree(tree, after), sorted(older), found.own_names, found.excludes)
        if left:
            raise _unlisted(left, str(old), new)
    return Plan("version", str(old), str(new), project, tuple(edits), notes=notes)


def _verify(tree: Tree, after: dict[str, bytes], new: Version, project: Project) -> None:
    """The edited tree must detect the same shape and agree on the new version."""
    again = inspect(OverlayTree(tree, after))
    if again.problems or not same_version(again.project.version, str(new)):
        raise AutoversionerError("malformed", "the edited files do not agree on the new version: " + "; ".join(again.problems))
    before_places = {(p.path, p.kind, p.role, p.count) for p in (project.source, *project.mirrors, *project.extras)}
    after_places = {(p.path, p.kind, p.role, p.count) for p in (again.project.source, *again.project.mirrors, *again.project.extras)}
    if before_places != after_places:
        raise AutoversionerError("malformed", "the edit changed which places carry the version")


def _write_all(root: Path, plan_: Plan) -> dict[Path, bytes]:
    """Write every edit or none. Returns the original bytes of each file, for a caller that must put them back."""
    done: list[tuple[Path, bytes]] = []
    temps: list[Path] = []
    try:
        staged: list[tuple[Path, Path, bytes]] = []
        for edit in plan_.edits:
            target = root / edit.path
            if target.is_symlink():
                raise AutoversionerError("symlink", "refusing to write through a symlink", edit.path)
            try:
                original = target.read_bytes()
            except OSError as exc:
                raise AutoversionerError("write-failed", f"cannot read: {exc.strerror}", edit.path) from exc
            if hashlib.sha256(original).hexdigest() != edit.before_sha256:
                raise AutoversionerError("stale", "the file changed since the plan was made", edit.path)
            fd, name = tempfile.mkstemp(prefix=f".{target.name}.av-", dir=target.parent)
            temp = Path(name)
            temps.append(temp)
            with os.fdopen(fd, "wb") as handle:
                handle.write(edit.after)
                handle.flush()
                os.fsync(handle.fileno())
            shutil.copymode(target, temp)
            staged.append((target, temp, original))
        for target, temp, original in staged:
            os.replace(temp, target)
            done.append((target, original))
        return dict(done)
    except BaseException as exc:
        for target, original in reversed(done):
            with contextlib.suppress(OSError):
                _restore(target, original)
        for temp in temps:
            with contextlib.suppress(OSError):
                temp.unlink()
        if isinstance(exc, AutoversionerError):
            raise
        if isinstance(exc, OSError):
            raise AutoversionerError("write-failed", f"write failed and was rolled back: {exc.strerror}") from exc
        raise


def _restore(target: Path, original: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=f".{target.name}.av-", dir=target.parent)
    with os.fdopen(fd, "wb") as handle:
        handle.write(original)
    shutil.copymode(target, name)
    os.replace(name, target)


def apply(
    plan_: Plan,
    *,
    allow_dirty: bool = False,
    commit: bool = False,
    tag: bool = False,
    message: str | None = None,
) -> Receipt:
    root = Path(plan_.project.root)
    if not plan_.edits:
        return Receipt(str(root), plan_.old, plan_.new)
    tag_name = f"{plan_.project.tag_prefix}{plan_.new}"
    if tag and not commit:
        raise AutoversionerError("tag-uncommitted", f"{tag_name} would point at a commit that does not carry the new version; commit the change (with its hooks) first, then tag")
    if tag and git.is_checkout(root) and git.tag_exists(root, tag_name):
        raise AutoversionerError("tag-exists", f"the tag {tag_name} already exists; it is never moved")
    if not allow_dirty:
        dirty = git.dirty_paths(root, [e.path for e in plan_.edits])
        if dirty:
            raise AutoversionerError("dirty", "uncommitted changes in files the plan edits: " + ", ".join(dirty))
    originals = _write_all(root, plan_)
    sha = None
    if commit:
        subject = _commit_message(plan_, message)
        try:
            sha = git.commit(root, [e.path for e in plan_.edits], subject)
        except AutoversionerError as exc:
            for target, original in originals.items():
                with contextlib.suppress(OSError):
                    _restore(target, original)
            raise AutoversionerError(exc.code, f"{exc.message}; no commit and no tag were made and every file is back as it was", exc.path) from exc
    if tag:
        try:
            git.create_tag(root, tag_name, f"{tag_name}")
        except AutoversionerError as exc:
            raise AutoversionerError(exc.code, f"the commit {sha} was made but: {exc.message}", exc.path) from exc
    return Receipt(str(root), plan_.old, plan_.new, tuple(sorted(e.path for e in plan_.edits)), sha, tag_name if tag else None)


def _commit_message(plan_: Plan, message: str | None) -> str:
    """The subject (or the caller's message), then the configured trailers in one paragraph; one already present is not repeated."""
    prefix = plan_.project.tag_prefix
    text = (message or (f"chore(release): {prefix}{plan_.new}" if plan_.kind == "version" else f"chore(deps): range to {plan_.new}")).rstrip("\n")
    present = {line.split(":", 1)[0].lower() for line in text.splitlines() if ": " in line}
    missing = [line for line in plan_.project.trailers if line.split(":", 1)[0].lower() not in present]
    if not missing:
        return text
    last = text.rsplit("\n\n", 1)[-1].splitlines()
    joins_trailers = "\n\n" in text and all(re.match(r"^[A-Za-z][A-Za-z0-9-]*: ", line) for line in last)
    return text + ("\n" if joins_trailers else "\n\n") + "\n".join(missing)


def bump(root: str | Path, target: str, **options: object) -> Receipt:
    plan_keys = {"repair", "date", "released"}
    plan_options = {k: v for k, v in options.items() if k in plan_keys}
    apply_options = {k: v for k, v in options.items() if k not in plan_keys}
    return apply(plan(root, target, **plan_options), **apply_options)  # type: ignore[arg-type]


def tag_current(root: str | Path, *, message: str | None = None) -> Receipt:
    """Tag the current version at HEAD. Refuses when the places disagree or the tag exists."""
    tree = _tree(root)
    found = inspect(tree)
    if found.problems:
        raise AutoversionerError("drift", "the places disagree: " + "; ".join(sorted(found.problems)))
    project = _with_root(found.project, tree)
    name = f"{project.tag_prefix}{project.version}"
    dirty = git.dirty_paths(Path(project.root), sorted({slot.path for slot in found.slots}))
    if dirty:
        raise AutoversionerError("dirty", f"{name} would point at a commit that lacks uncommitted changes in: " + ", ".join(dirty))
    git.create_tag(Path(project.root), name, message or name)
    return Receipt(project.root, project.version, project.version, (), None, name)
