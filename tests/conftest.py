from __future__ import annotations

import os
from pathlib import Path

import pytest


def write(root: Path, files: dict[str, str | bytes]) -> Path:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def read(root: Path, rel: str) -> str:
    return (root / rel).read_bytes().decode("utf-8")


@pytest.fixture(autouse=True)
def _own_git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test commits as the test identity and ignores the git settings of the machine it runs on."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")


@pytest.fixture
def make(tmp_path: Path):
    def _make(files: dict[str, str | bytes]) -> Path:
        return write(tmp_path, files)

    return _make


PYPROJECT = '[project]\nname = "demo-pkg"\nversion = "1.2.3"\ndependencies = ["scion-sdk[mcp]>=0.17.1,<0.18"]\n'
UV_LOCK = (
    'version = 1\n\n[[package]]\nname = "demo-pkg"\nversion = "1.2.3"\nsource = { editable = "." }\n\n'
    '[[package]]\nname = "other"\nversion = "1.2.3"\nsource = { registry = "https://pypi.org/simple" }\n'
)
