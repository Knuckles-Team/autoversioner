"""``X.Y.Z`` with one optional ``dev`` suffix. Nothing else is a version here.

Calendar-looking numbers (``10.2.3``, ``12.0.1``) are ordinary versions: this module never guesses a date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from autoversioner.errors import AutoversionerError

_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:[.-]dev(0|[1-9]\d*))?$")
Part = Literal["major", "minor", "patch"]
PARTS: tuple[str, ...] = ("major", "minor", "patch")


@dataclass(frozen=True, order=False)
class Version:
    major: int
    minor: int
    patch: int
    dev: int | None = None

    @classmethod
    def parse(cls, text: str) -> Version:
        match = _PATTERN.match(text.strip()) if isinstance(text, str) else None
        if match is None:
            raise AutoversionerError("bad-version", f"{text!r} is not MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCH.devN")
        major, minor, patch, dev = match.groups()
        return cls(int(major), int(minor), int(patch), None if dev is None else int(dev))

    @classmethod
    def try_parse(cls, text: str) -> Version | None:
        try:
            return cls.parse(text)
        except AutoversionerError:
            return None

    def _key(self) -> tuple[int, int, int, int, int]:
        # a dev build sorts before the release it leads to
        return (self.major, self.minor, self.patch, 0 if self.dev is not None else 1, self.dev or 0)

    def __lt__(self, other: Version) -> bool:
        return self._key() < other._key()

    def __le__(self, other: Version) -> bool:
        return self._key() <= other._key()

    def __gt__(self, other: Version) -> bool:
        return self._key() > other._key()

    def __ge__(self, other: Version) -> bool:
        return self._key() >= other._key()

    def bump(self, part: str) -> Version:
        """The next release for ``part``. A dev build of ``X.Y.Z`` bumps ``patch`` to ``X.Y.Z`` itself."""
        if part not in PARTS:
            raise AutoversionerError("bad-version", f"{part!r} is not one of major, minor, patch")
        if self.dev is not None and part == "patch":
            return Version(self.major, self.minor, self.patch)
        if part == "major":
            return Version(self.major + 1, 0, 0)
        if part == "minor":
            return Version(self.major, self.minor + 1, 0)
        return Version(self.major, self.minor, self.patch + 1)

    def render(self, style: str = "pep440") -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        if self.dev is None:
            return base
        return f"{base}-dev{self.dev}" if style == "semver" else f"{base}.dev{self.dev}"

    def __str__(self) -> str:
        return self.render()


def same_version(left: str, right: str) -> bool:
    """Two spellings of one version are equal; unparseable text compares as text."""
    a, b = Version.try_parse(left), Version.try_parse(right)
    if a is not None and b is not None:
        return a == b
    return left == right
