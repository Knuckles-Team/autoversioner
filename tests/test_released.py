"""A version is only good when it is higher than what the index and the tags already hold."""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from autoversioner import AutoversionerError, check, plan, released_versions
from autoversioner.cli import main

PYPROJECT = '[project]\nname = "demo-pkg"\nversion = "2.4.19"\n'
ANSWERS: dict[str, bytes] = {}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = ANSWERS.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(body or b"{}")

    def log_message(self, *args: object) -> None:
        return


@pytest.fixture
def index(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    ANSWERS.clear()
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    for name in ("AUTOVERSIONER_PYPI_URL", "AUTOVERSIONER_NPM_URL", "AUTOVERSIONER_CRATES_URL"):
        monkeypatch.setenv(name, url)
    yield ANSWERS
    server.shutdown()
    server.server_close()


def _pypi(*versions: tuple[str, bool]) -> bytes:
    return json.dumps({"releases": {v: [{"yanked": y}] for v, y in versions}}).encode()


def _repo(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    for rel, text in (files or {"pyproject.toml": PYPROJECT}).items():
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return tmp_path


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=root, check=True, capture_output=True)


def test_check_refuses_a_version_the_index_already_passed(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.4.19", False), ("2.5.0", False))
    report = check(_repo(tmp_path), released=released_versions(tmp_path, tags=False))
    assert not report.ok
    assert any("2.4.19 is not higher than the released 2.5.0 (pypi)" in p for p in report.problems)


def test_check_passes_when_higher_and_yanked_versions_do_not_count(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.4.18", False), ("2.9.0", True), ("2.5.0rc1", False))
    released = released_versions(_repo(tmp_path), tags=False)
    assert check(tmp_path, released=released).ok
    assert released.highest() is not None and released.highest().version == "2.4.18"  # type: ignore[union-attr]


def test_unknown_package_has_no_releases(tmp_path: Path, index: dict[str, bytes]) -> None:
    released = released_versions(_repo(tmp_path), tags=False)
    assert released.seen == () and check(tmp_path, released=released).ok


def test_bump_starts_from_the_highest_release_and_says_so(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.5.0", False))
    result = plan(_repo(tmp_path), "patch", released=released_versions(tmp_path, tags=False))
    assert (result.old, result.new) == ("2.4.19", "2.5.1")
    assert result.notes and "behind the released 2.5.0 (pypi)" in result.notes[0]


def test_bump_without_a_higher_release_is_unchanged_and_silent(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.4.18", False))
    result = plan(_repo(tmp_path), "patch", released=released_versions(tmp_path, tags=False))
    assert result.new == "2.4.20" and result.notes == ()


def test_set_below_a_release_refuses_with_both_numbers(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.5.0", False))
    with pytest.raises(AutoversionerError) as caught:
        plan(_repo(tmp_path), "2.4.20", released=released_versions(tmp_path, tags=False))
    assert caught.value.code == "not-newer"
    assert "2.4.20" in caught.value.message and "2.5.0" in caught.value.message


def test_unreachable_index_refuses_plainly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("AUTOVERSIONER_PYPI_URL", "http://127.0.0.1:9")
    _repo(tmp_path)
    assert main(["check", "--root", str(tmp_path), "--released"]) == 1
    assert "could not compare with the index" in capsys.readouterr().err
    with pytest.raises(AutoversionerError) as caught:
        released_versions(tmp_path)
    assert caught.value.code == "unreachable"


def test_tags_count_but_the_tag_on_head_is_the_release_itself(tmp_path: Path, index: dict[str, bytes]) -> None:
    root = _repo(tmp_path)
    _git(root, "init", "-q")
    _git(root, "add", "pyproject.toml")
    _git(root, "commit", "-q", "-m", "x")
    _git(root, "tag", "v2.4.19")
    assert check(root, released=released_versions(root, index=False)).ok
    _git(root, "commit", "-q", "--allow-empty", "-m", "y")
    report = check(root, released=released_versions(root, index=False))
    assert not report.ok and "(tag)" in report.problems[0]


def test_npm_and_crates_are_read(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/@scope%2Fpkg"] = json.dumps({"versions": {"1.0.0": {}, "1.2.0": {}}}).encode()
    root = _repo(tmp_path, {"package.json": '{"name": "@scope/pkg", "version": "1.0.0"}\n'})
    assert released_versions(root, tags=False).highest().version == "1.2.0"  # type: ignore[union-attr]
    (root / "package.json").unlink()
    index["/api/v1/crates/demo"] = json.dumps({"versions": [{"num": "0.3.0", "yanked": False}, {"num": "0.9.0", "yanked": True}]}).encode()
    root = _repo(tmp_path, {"Cargo.toml": '[package]\nname = "demo"\nversion = "0.2.0"\n'})
    assert released_versions(root, tags=False).highest().version == "0.3.0"  # type: ignore[union-attr]


def test_a_retry_of_the_release_on_head_passes_and_a_later_commit_does_not(tmp_path: Path, index: dict[str, bytes]) -> None:
    """A publish that stopped half way left files on the index: the same tagged commit may finish, nothing else may."""
    index["/pypi/demo-pkg/json"] = _pypi(("2.4.18", False), ("2.4.19", False))
    root = _repo(tmp_path)
    for args in (("init", "-q"), ("add", "pyproject.toml"), ("commit", "-qm", "x"), ("tag", "v2.4.19")):
        _git(root, *args)
    assert check(root, released=released_versions(root)).ok
    _git(root, "commit", "-q", "--allow-empty", "-m", "later")
    assert not check(root, released=released_versions(root)).ok


def test_a_withdrawn_number_is_never_used_again(tmp_path: Path, index: dict[str, bytes]) -> None:
    index["/pypi/demo-pkg/json"] = _pypi(("2.4.18", False), ("2.4.19", True))
    report = check(_repo(tmp_path), released=released_versions(tmp_path, tags=False))
    assert any("2.4.19 was released and withdrawn (pypi)" in p for p in report.problems)
