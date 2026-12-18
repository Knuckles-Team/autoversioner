"""The few git operations a bump needs. Plain ``git`` through ``subprocess``; never force, never move a tag."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from autoversioner.errors import AutoversionerError

# A hook-driven run carries these; they would point git at the wrong repository.
_AMBIENT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")


def run(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in _AMBIENT}
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=env, check=False, encoding="utf-8")
    except OSError as exc:
        raise AutoversionerError("git-failed", f"cannot run git: {exc.strerror}") from exc
    if check and done.returncode != 0:
        raise AutoversionerError("git-failed", f"git {args[0]} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done


def is_checkout(root: Path) -> bool:
    return run(root, "rev-parse", "--is-inside-work-tree", check=False).stdout.strip() == "true"


def dirty_paths(root: Path, paths: list[str]) -> list[str]:
    """The given paths that have uncommitted changes (staged, unstaged or untracked)."""
    if not paths or not is_checkout(root):
        return []
    out = run(root, "status", "--porcelain", "-z", "--", *paths).stdout
    return sorted({entry[3:] for entry in out.split("\0") if len(entry) > 3})


def staged_paths(root: Path) -> list[str]:
    return [p for p in run(root, "diff", "--cached", "--name-only", "-z").stdout.split("\0") if p]


def commit(root: Path, paths: list[str], message: str) -> str:
    """Commit exactly ``paths`` with the repository's hooks. A failed commit leaves nothing staged."""
    if not is_checkout(root):
        raise AutoversionerError("git-failed", "commit requested but the root is not a git checkout")
    other = [p for p in staged_paths(root) if p not in paths]
    if other:
        raise AutoversionerError("dirty", f"other changes are staged: {', '.join(other)}")
    run(root, "add", "--", *paths)
    done = run(root, "commit", "-m", message, "--", *paths, check=False)
    if done.returncode != 0:
        unstage(root, paths)
        raise AutoversionerError("git-failed", f"git commit failed: {(done.stderr.strip() or done.stdout.strip())[-600:]}")
    return run(root, "rev-parse", "HEAD").stdout.strip()


def unstage(root: Path, paths: list[str]) -> None:
    """Put ``paths`` back to unstaged. Works before the first commit too."""
    if run(root, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode == 0:
        run(root, "reset", "-q", "--", *paths, check=False)
    else:
        run(root, "rm", "-q", "--cached", "--", *paths, check=False)


def version_tags(root: Path, prefix: str) -> list[str]:
    """The version text of every tag that starts with ``prefix`` and is followed by a digit."""
    if not is_checkout(root):
        return []
    names = run(root, "tag", "--list", f"{prefix}[0-9]*", check=False).stdout.split()
    return sorted({name[len(prefix) :] for name in names})


def tag_exists(root: Path, name: str) -> bool:
    return run(root, "rev-parse", "-q", "--verify", f"refs/tags/{name}", check=False).returncode == 0


def create_tag(root: Path, name: str, message: str) -> None:
    if tag_exists(root, name):
        raise AutoversionerError("tag-exists", f"the tag {name} already exists; it is never moved")
    run(root, "tag", "-a", name, "-m", message)
