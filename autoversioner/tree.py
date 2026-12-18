"""A read-only view of a repository: the files on disk, or the files as they would be after a plan.

Detection and checking read through a tree, so the result of a plan can be verified in memory before any file is written.
"""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from autoversioner.errors import AutoversionerError

SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "target",
        "build",
        "dist",
        "__pycache__",
        ".tox",
        ".nox",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        ".gradle",
        ".next",
        "site-packages",
        ".pipelines-results",
        ".worktrees",
    }
)
MAX_DEPTH = 6


def clean_relative(path: str) -> str:
    """Normalise a repository-relative path to ``/`` separators and refuse anything that escapes the root."""
    text = path.replace("\\", "/")
    pure = PurePosixPath(text)
    if not text or pure.is_absolute() or ".." in pure.parts or "\x00" in text or (len(text) > 1 and text[1] == ":"):
        raise AutoversionerError("malformed", f"{path!r} is not a repository-relative path")
    cleaned = pure.as_posix()
    if cleaned == ".":
        raise AutoversionerError("malformed", f"{path!r} is not a repository-relative path")
    return cleaned


def join(base: str, name: str) -> str:
    """Join a directory (``""`` for the root) and a name with ``/``."""
    return f"{base}/{name}" if base else name


class Tree:
    """The interface: ``read``, ``files``."""

    def read(self, rel: str) -> bytes | None:
        raise NotImplementedError

    def files(self) -> list[str]:
        raise NotImplementedError

    def swept(self) -> list[str]:
        """Every file a sweep for stale versions reads. Defaults to :meth:`files`."""
        return self.files()

    def text(self, rel: str) -> str | None:
        data = self.read(rel)
        if data is None:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AutoversionerError("malformed", "file is not valid UTF-8", rel) from exc

    def exists(self, rel: str) -> bool:
        return self.read(rel) is not None


class DiskTree(Tree):
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise AutoversionerError("no-source", f"{root} is not a directory")
        self._files: list[str] | None = None

    def read(self, rel: str) -> bytes | None:
        path = self.root / clean_relative(rel)
        try:
            return path.read_bytes()
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return None
        except OSError as exc:
            raise AutoversionerError("malformed", f"cannot read: {exc.strerror}", rel) from exc

    def files(self) -> list[str]:
        if self._files is None:
            found: list[str] = []
            base_depth = len(self.root.parts)
            for dirpath, dirnames, filenames in os.walk(self.root):
                depth = len(Path(dirpath).parts) - base_depth
                dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and depth < MAX_DEPTH)
                for name in sorted(filenames):
                    rel = Path(dirpath, name).relative_to(self.root).as_posix()
                    found.append(rel)
            self._files = found
        return self._files

    def swept(self) -> list[str]:
        """The files git tracks plus the ones it would add (not ignored), at any depth; the walk without git."""
        from autoversioner import git

        if git.is_checkout(self.root):
            listed = git.run(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout
            return sorted({p for p in listed.split("\0") if p})
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            found += [Path(dirpath, name).relative_to(self.root).as_posix() for name in sorted(filenames)]
        return found


class OverlayTree(Tree):
    """The base tree with some files replaced."""

    def __init__(self, base: Tree, replaced: dict[str, bytes]) -> None:
        self.base, self.replaced = base, replaced

    def read(self, rel: str) -> bytes | None:
        rel = clean_relative(rel)
        return self.replaced[rel] if rel in self.replaced else self.base.read(rel)

    def files(self) -> list[str]:
        return sorted(set(self.base.files()) | set(self.replaced))

    def swept(self) -> list[str]:
        return sorted(set(self.base.swept()) | set(self.replaced))
