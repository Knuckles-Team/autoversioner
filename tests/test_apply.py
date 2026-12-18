"""All or nothing, idempotence, Windows line endings and paths, git."""

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from autoversioner import AutoversionerError, apply, bump, check, plan
from tests.conftest import PYPROJECT, UV_LOCK, read


def snapshot(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts}


# spec: AUTOVERSIONER-ENGINE-R001.7
def test_crlf_files_keep_their_line_endings(make):
    root = make(
        {
            "pyproject.toml": PYPROJECT.replace("\n", "\r\n"),
            "uv.lock": UV_LOCK.replace("\n", "\r\n"),
            "CHANGELOG.md": "## [Unreleased]\r\n\r\n- x\r\n",
        }
    )
    bump(root, "patch", date="2026-01-02")
    for rel in ("pyproject.toml", "uv.lock", "CHANGELOG.md"):
        data = (root / rel).read_bytes()
        assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")
    assert (root / "CHANGELOG.md").read_bytes() == b"## [Unreleased]\r\n\r\n## [1.2.4] - 2026-01-02\r\n\r\n- x\r\n"
    assert check(root).ok


def test_bom_is_kept(make):
    root = make({"pyproject.toml": b"\xef\xbb\xbf" + PYPROJECT.encode()})
    bump(root, "patch")
    assert (root / "pyproject.toml").read_bytes().startswith(b"\xef\xbb\xbf[project]")


# spec: AUTOVERSIONER-ENGINE-R001.6
def test_idempotent(make):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK})
    bump(root, "minor")
    after = snapshot(root)
    again = plan(root, "1.3.0")
    assert again.noop and again.edits == () and again.touched == ()
    assert apply(again).written == ()
    assert snapshot(root) == after


# spec: AUTOVERSIONER-ENGINE-R001.4
def test_plan_writes_nothing(make):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK})
    before = snapshot(root)
    result = plan(root, "major")
    assert result.touched == ("pyproject.toml", "uv.lock") and snapshot(root) == before
    assert result.to_dict()["edits"][0]["changes"][0]["new"] == "2.0.0"


# spec: AUTOVERSIONER-ENGINE-R001.5
def test_failure_part_way_restores_every_file(make, monkeypatch):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK, "CHANGELOG.md": "## [Unreleased]\n"})
    before = snapshot(root)
    real = os.replace
    calls = {"n": 0}

    def failing(src, dst, *a, **k):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError(28, "No space left on device")
        return real(src, dst, *a, **k)

    result = plan(root, "patch")
    assert len(result.edits) == 3
    monkeypatch.setattr(os, "replace", failing)
    with pytest.raises(AutoversionerError) as err:
        apply(result)
    monkeypatch.undo()
    assert err.value.code == "write-failed"
    assert snapshot(root) == before
    assert not [p for p in root.rglob("*.av-*")]  # no temporary file is left behind


def test_a_file_changed_since_the_plan_is_refused_and_nothing_is_written(make):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK})
    result = plan(root, "patch")
    (root / "uv.lock").write_text(UV_LOCK + "# edited\n")
    before = snapshot(root)
    with pytest.raises(AutoversionerError) as err:
        apply(result)
    assert err.value.code == "stale" and snapshot(root) == before


def test_symlink_is_refused(make, tmp_path):
    root = make({})
    real = tmp_path.parent / f"{tmp_path.name}-real.toml"
    real.write_text(PYPROJECT)
    (root / "pyproject.toml").symlink_to(real)
    with pytest.raises(AutoversionerError) as err:
        bump(root, "patch")
    assert err.value.code == "symlink"
    assert 'version = "1.2.3"' in real.read_text()


def test_windows_paths_are_normalised(make):
    from autoversioner.tree import clean_relative

    assert clean_relative("docs\\sub\\f.md") == "docs/sub/f.md"
    for bad in ("C:\\x", "..\\x", "/etc/passwd", "a/../../b", ""):
        with pytest.raises(AutoversionerError):
            clean_relative(bad)
    root = make(
        {
            "pyproject.toml": PYPROJECT + '\n[[tool.autoversioner.extra]]\npath = "docs\\\\v.txt"\ntemplate = "v={version}"\nreason = "r"\n',
            "docs/v.txt": "v=1.2.3\n",
        }
    )
    bump(root, "patch")
    assert read(root, "docs/v.txt") == "v=1.2.4\n"


def git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "T",
        "GIT_AUTHOR_EMAIL": "t@example.test",
        "GIT_COMMITTER_NAME": "T",
        "GIT_COMMITTER_EMAIL": "t@example.test",
    }
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


@pytest.fixture
def repo(make):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK, "other.txt": "x"})
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "--", "pyproject.toml", "uv.lock", "other.txt")
    git(root, "commit", "-q", "-m", "init")
    return root


def test_commit_and_tag_are_opt_in(repo):
    bump(repo, "patch")
    assert git(repo, "tag") == "" and git(repo, "rev-list", "--count", "HEAD") == "1"
    git(repo, "checkout", "-q", "--", ".")
    receipt = bump(repo, "minor", commit=True, tag=True)
    assert receipt.tag == "v1.3.0" and git(repo, "tag") == "v1.3.0"
    assert git(repo, "rev-list", "--count", "HEAD") == "2" and receipt.commit == git(repo, "rev-parse", "HEAD")
    assert git(repo, "diff", "--name-only", "HEAD~1", "HEAD").split() == ["pyproject.toml", "uv.lock"]
    assert git(repo, "tag", "-l", "--format=%(objecttype)") == "tag"  # annotated


def test_dirty_file_is_refused_unless_allowed(repo):
    (repo / "pyproject.toml").write_text(PYPROJECT + "# local\n")
    with pytest.raises(AutoversionerError) as err:
        bump(repo, "patch")
    assert err.value.code == "dirty" and "1.2.3" in read(repo, "pyproject.toml")
    bump(repo, "patch", allow_dirty=True)
    assert 'version = "1.2.4"' in read(repo, "pyproject.toml")


# spec: AUTOVERSIONER-ENGINE-R001.8
def test_a_tag_is_never_moved(repo):
    git(repo, "tag", "v1.2.4")
    before = snapshot(repo)
    with pytest.raises(AutoversionerError) as err:
        bump(repo, "patch", commit=True, tag=True)
    assert err.value.code == "tag-exists" and snapshot(repo) == before


def test_other_staged_changes_stop_the_commit(repo):
    (repo / "other.txt").write_text("changed")
    git(repo, "add", "--", "other.txt")
    with pytest.raises(AutoversionerError) as err:
        bump(repo, "patch", commit=True)
    assert err.value.code == "dirty"
