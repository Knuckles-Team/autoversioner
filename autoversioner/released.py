"""What has already been released: the package index and the version tags, compared with the declared version.

A declared version is not proof that it is the newest. A package can carry a higher version on the index than on
its main branch, and a bump computed from the declared number then publishes below it. :func:`released_versions`
reads the index (PyPI, npm or crates, by the detected ecosystem) and the local version tags once. :meth:`Released.refusal`
and the ``released`` option of :func:`autoversioner.check` and :func:`autoversioner.plan` use that one answer.

Network use is explicit: nothing in this module runs unless a caller asks for it. An index that cannot be reached
refuses with ``unreachable``; a package the index has never heard of (HTTP 404) has no released versions.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autoversioner import git
from autoversioner.detect import inspect
from autoversioner.errors import AutoversionerError
from autoversioner.model import as_dict
from autoversioner.tree import DiskTree
from autoversioner.version import Version

TIMEOUT_SECONDS = 20.0
USER_AGENT = "autoversioner"
INDEX_ENV = {"python": "AUTOVERSIONER_PYPI_URL", "npm": "AUTOVERSIONER_NPM_URL", "cargo": "AUTOVERSIONER_CRATES_URL"}
INDEX_DEFAULT = {"python": "https://pypi.org", "npm": "https://registry.npmjs.org", "cargo": "https://crates.io"}
INDEX_NAME = {"python": "pypi", "npm": "npm", "cargo": "crates"}
_RELEASE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:\.post\d+)?$")

Fetch = Callable[[str], bytes | None]
"""Read one URL. ``None`` means the index answered 404. Any other failure raises ``AutoversionerError('unreachable')``."""


@dataclass(frozen=True)
class Seen:
    version: str
    source: str  # pypi | npm | crates | tag
    at_head: bool = False  # the release of this very commit (its tag, and its files on a retry), not an earlier one
    yanked: bool = False  # withdrawn: it blocks only its own number, which an index never accepts again


@dataclass(frozen=True)
class Released:
    """Every released version that was found, and the places that were read."""

    package: str | None
    seen: tuple[Seen, ...] = ()
    read: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()

    def highest(self, *, include_head_tags: bool = True) -> Seen | None:
        pool = [s for s in self.seen if not s.yanked and (include_head_tags or not s.at_head)]
        return max(pool, key=lambda s: Version.parse(s.version)) if pool else None

    def refusal(self, candidate: str | Version) -> AutoversionerError | None:
        """``None`` when ``candidate`` is higher than every release, else the ``not-newer`` refusal naming both numbers."""
        new = candidate if isinstance(candidate, Version) else Version.parse(candidate)
        used = next((s for s in self.seen if s.yanked and not s.at_head and Version.parse(s.version) == new), None)
        if used is not None:
            return AutoversionerError("not-newer", f"{new} was released and withdrawn ({used.source}); its number cannot be used again")
        top = self.highest(include_head_tags=False)
        if top is None:
            return None
        if new > Version.parse(top.version):
            return None
        return AutoversionerError("not-newer", f"{new} is not higher than the released {top.version} ({top.source})")

    def to_dict(self) -> dict[str, Any]:
        return as_dict(self)


def http_fetch(url: str) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return bytes(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise AutoversionerError("unreachable", f"could not compare with the index: {url} answered HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise AutoversionerError("unreachable", f"could not compare with the index: {url} is not reachable ({reason})") from exc


def _final(text: str) -> Version | None:
    """A final release number. Pre-releases of a final are lower than it and never block it, so they are not counted."""
    match = _RELEASE.match(text.strip())
    if match:
        return Version(int(match[1]), int(match[2]), int(match[3]))
    return Version.try_parse(text)


def _base(ecosystem: str) -> str:
    return os.environ.get(INDEX_ENV[ecosystem], INDEX_DEFAULT[ecosystem]).rstrip("/")


def _json(raw: bytes | None, url: str) -> dict[str, Any]:
    if raw is None:
        return {}
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AutoversionerError("unreachable", f"could not compare with the index: {url} did not answer JSON") from exc
    if not isinstance(data, dict):
        raise AutoversionerError("unreachable", f"could not compare with the index: {url} did not answer an object")
    return data


def _index_versions(ecosystem: str, name: str, fetch: Fetch) -> tuple[list[tuple[str, bool]], str]:
    """The version strings the index lists for ``name``, each with whether it is yanked, and the URL that was read."""
    base = _base(ecosystem)
    if ecosystem == "python":
        url = f"{base}/pypi/{urllib.parse.quote(name.lower().replace('_', '-'), safe='')}/json"
        releases = _json(fetch(url), url).get("releases") or {}
        return [(v, all(f.get("yanked") for f in files)) for v, files in releases.items() if files], url
    if ecosystem == "npm":
        url = f"{base}/{urllib.parse.quote(name, safe='@')}"
        return [(v, False) for v in _json(fetch(url), url).get("versions") or {}], url
    if ecosystem == "cargo":
        url = f"{base}/api/v1/crates/{urllib.parse.quote(name, safe='')}"
        return [(v["num"], bool(v.get("yanked"))) for v in _json(fetch(url), url).get("versions") or []], url
    raise AutoversionerError("no-source", f"no package index is known for the {ecosystem or 'unknown'} ecosystem")


def released_versions(root: str | Path, *, fetch: Fetch | None = None, index: bool = True, tags: bool = True) -> Released:
    """Read the released versions of the repository at ``root``: the index and the version tags."""
    project = inspect(DiskTree(root)).project
    tagged = git.is_checkout(Path(root))
    head = set(git.run(Path(root), "tag", "--points-at", "HEAD", check=False).stdout.split()) if tagged else set()
    own = {_final(name[len(project.tag_prefix) :]) for name in head if name.startswith(project.tag_prefix)} - {None}
    seen: list[Seen] = []
    read: list[str] = []
    ignored: list[str] = []
    if index:
        if not project.name:
            raise AutoversionerError("no-source", "the package has no name to look up on the index")
        versions, url = _index_versions(project.ecosystem, project.name, fetch or http_fetch)
        read.append(url)
        for text, yanked in versions:
            found = _final(text)
            if found is None:
                ignored.append(text)
            else:
                seen.append(Seen(str(found), INDEX_NAME[project.ecosystem], found in own, yanked))
    if tags and tagged:
        for name in git.run(Path(root), "tag", "--list", f"{project.tag_prefix}*", check=False).stdout.split():
            found = _final(name[len(project.tag_prefix) :])
            if found is None:
                ignored.append(name)
            else:
                seen.append(Seen(str(found), "tag", name in head))
        read.append("git tags")
    return Released(project.name, tuple(seen), tuple(read), tuple(ignored))
