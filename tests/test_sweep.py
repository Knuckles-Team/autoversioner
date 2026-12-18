"""Catch every instance of the previous version, and the quirks of the tool this one replaced."""

import json
import subprocess
from pathlib import Path

import pytest

from autoversioner import AutoversionerError, apply, bump, check, plan, tag_current
from autoversioner.cli import main
from autoversioner.tree import DiskTree
from tests.conftest import PYPROJECT, UV_LOCK, read


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file() and ".git" not in p.parts}


def refused(root: Path, target: str = "patch", **options: object) -> AutoversionerError:
    with pytest.raises(AutoversionerError) as err:
        bump(root, target, **options)
    return err.value


EXCLUDE = '\n[[tool.autoversioner.exclude]]\npath = "{path}"\nreason = "{reason}"\n'


# spec: AUTOVERSIONER-ENGINE-R001.18
def test_an_unlisted_file_that_names_the_version_refuses_the_bump(make):
    root = make({"pyproject.toml": PYPROJECT, "docs/deep/a/b/c/d/e/f/g/install.md": "intro\npip install demo-pkg==1.2.3\n"})
    before = snapshot(root)
    error = refused(root)
    assert error.code == "unlisted"
    assert "docs/deep/a/b/c/d/e/f/g/install.md:2" in str(error)
    assert [(f.path, f.line) for f in error.details] == [("docs/deep/a/b/c/d/e/f/g/install.md", 2)]
    assert snapshot(root) == before  # nothing was half-written


# spec: AUTOVERSIONER-ENGINE-R001.18
def test_a_declared_exclusion_with_a_reason_lets_the_bump_through(make):
    root = make({"pyproject.toml": PYPROJECT + EXCLUDE.format(path="docs/old.md", reason="quotes the first release"), "docs/old.md": "first shipped as 1.2.3\n"})
    bump(root, "patch")
    assert read(root, "docs/old.md") == "first shipped as 1.2.3\n"
    assert 'version = "1.2.4"' in read(root, "pyproject.toml")


# spec: AUTOVERSIONER-ENGINE-R001.18
@pytest.mark.parametrize(
    "block",
    [
        '\n[[tool.autoversioner.exclude]]\npath = "docs/old.md"\n',
        EXCLUDE.format(path="docs/missing.md", reason="r"),
        '\n[[tool.autoversioner.exclude]]\npath = "a"\nglob = "b"\nreason = "r"\n',
    ],
)
def test_an_exclusion_needs_a_reason_and_a_real_file(make, block):
    root = make({"pyproject.toml": PYPROJECT + block, "docs/old.md": "1.2.3\n"})
    assert refused(root).code == "malformed"


# spec: AUTOVERSIONER-ENGINE-R001.18
def test_the_sweep_reads_what_git_tracks_and_would_add_but_not_what_it_ignores(make):
    root = make({"pyproject.toml": PYPROJECT, ".gitignore": "ignored/\n", "ignored/x.md": "1.2.3\n", "new.md": "1.2.3\n"})
    git(root, "init", "-q", "-b", "main")
    error = refused(root)
    assert [f.path for f in error.details] == ["new.md"]  # untracked and not ignored counts; ignored does not


# spec: AUTOVERSIONER-ENGINE-R001.19
def test_a_version_is_matched_as_a_whole_token(make):
    from autoversioner.sweep import sweep

    tree = DiskTree(
        make({"a.txt": "11.2.3 1.2.30 1.2.3.1 1.2.3rc1 1.2.3-rc1 1.2.3+local 21.2.3 x1.2.3 1.2.3a1 1.2.3.dev4\n", "b.txt": "v1.2.3 demo-1.2.3-py3-none-any.whl (1.2.3). 1.2.3\n"})
    )
    found = sweep(tree, ["1.2.3"], [])
    assert [(f.path, f.line) for f in found] == [("b.txt", 1)] * 4


# spec: AUTOVERSIONER-ENGINE-R001.19
def test_a_pin_that_only_starts_like_the_version_is_not_rewritten(make):
    docker = "RUN pip install demo_pkg==1.2.3.1\nRUN pip install demo_pkg==1.2.3\n"
    root = make({"pyproject.toml": PYPROJECT, "docker/Dockerfile": docker, "VERSIONS": "image 1.2.3.1\n"})
    bump(root, "patch")
    assert read(root, "docker/Dockerfile") == "RUN pip install demo_pkg==1.2.3.1\nRUN pip install demo_pkg==1.2.4\n"


# spec: AUTOVERSIONER-ENGINE-R001.19
def test_a_declared_template_does_not_match_inside_a_longer_version(make):
    cfg = '\n[[tool.autoversioner.extra]]\npath = "v.txt"\ntemplate = "image {version}"\nreason = "r"\n'
    root = make({"pyproject.toml": PYPROJECT + cfg, "v.txt": "image 1.2.3\nother 1.2.3.1\n"})
    bump(root, "patch")
    assert read(root, "v.txt") == "image 1.2.4\nother 1.2.3.1\n"
    root2 = make({"pyproject.toml": PYPROJECT + cfg, "v2.txt": "x"})
    (root2 / "v.txt").write_text("image 1.2.3.1\n")
    assert refused(root2).code == "malformed"  # the template finds no whole version, so the declaration is wrong


# spec: AUTOVERSIONER-ENGINE-R001.20
def test_third_party_pins_and_history_are_never_rewritten_or_counted(make):
    files = {
        "pyproject.toml": PYPROJECT.replace('dependencies = ["scion-sdk[mcp]>=0.17.1,<0.18"]', 'dependencies = ["requests==1.2.3", "scion-sdk[mcp]>=0.17.1,<0.18"]'),
        "uv.lock": UV_LOCK,
        "requirements.txt": "requests==1.2.3\nother>=1.2.3\n",
        "CHANGELOG.md": "## [Unreleased]\n\n## [1.2.3] - 2026-01-01\n\n- Fixed 1.2.3\n",
        "package-lock.json": json.dumps({"name": "x", "packages": {"": {}, "node_modules/left": {"version": "1.2.3"}}}),
        "Cargo.lock": '[[package]]\nname = "serde"\nversion = "1.2.3"\n',
    }
    root = make(files)
    bump(root, "patch")
    assert '"requests==1.2.3"' in read(root, "pyproject.toml") and read(root, "requirements.txt") == files["requirements.txt"]
    assert 'name = "other"\nversion = "1.2.3"' in read(root, "uv.lock")
    assert "- Fixed 1.2.3" in read(root, "CHANGELOG.md") and 'name = "serde"\nversion = "1.2.3"' in read(root, "Cargo.lock")


# spec: AUTOVERSIONER-ENGINE-R001.20
@pytest.mark.parametrize(
    "files",
    [
        {"pyproject.toml": PYPROJECT.replace("dependencies = [", 'dependencies = ["demo_pkg==1.2.3", ')},
        {"pyproject.toml": PYPROJECT, "requirements.txt": "demo-pkg==1.2.3\n"},
    ],
)
def test_a_pin_on_our_own_package_is_refused_with_the_command(make, files):
    error = refused(make(files))
    assert error.code == "unlisted" and "autoversioner range" in error.details[0].hint


# spec: AUTOVERSIONER-ENGINE-R001.21
def test_a_lock_entry_of_our_own_package_that_cannot_be_edited_is_refused_with_the_command(make):
    lock = UV_LOCK.replace('source = { editable = "." }', 'source = { registry = "https://pypi.org/simple" }')
    error = refused(make({"pyproject.toml": PYPROJECT, "uv.lock": lock}))
    assert error.code == "unlisted" and error.details[0].path == "uv.lock" and "uv lock" in str(error)


def _hook_repo(make, hook: str) -> Path:
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK})
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "add", "--", "pyproject.toml", "uv.lock")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "commit", "-q", "-m", "init")
    path = root / ".git" / "hooks" / "pre-commit"
    path.write_text(hook)
    path.chmod(0o755)
    return root


# spec: AUTOVERSIONER-ENGINE-R001.22
def test_a_failing_hook_leaves_no_commit_no_tag_and_no_half_bump(make):
    root = _hook_repo(make, "#!/bin/sh\necho hook says no >&2\nexit 1\n")
    before = snapshot(root)
    error = refused(root, commit=True, tag=True)
    assert error.code == "git-failed" and "hook says no" in str(error) and "back as it was" in str(error)
    assert snapshot(root) == before and git(root, "tag") == "" and git(root, "rev-list", "--count", "HEAD") == "1"
    assert git(root, "diff", "--cached", "--name-only") == "" and git(root, "status", "--porcelain") == ""


# spec: AUTOVERSIONER-ENGINE-R001.22
def test_a_passing_hook_commits_and_tags_only_when_told(make):
    root = _hook_repo(make, "#!/bin/sh\nexit 0\n")
    bump(root, "patch", commit=True)
    assert git(root, "tag") == "" and git(root, "rev-list", "--count", "HEAD") == "2"
    bump(root, "patch", commit=True, tag=True)
    assert git(root, "tag") == "v1.2.5"


# spec: AUTOVERSIONER-ENGINE-R001.22
def test_a_tag_needs_the_commit_that_carries_the_version(make):
    root = _hook_repo(make, "#!/bin/sh\nexit 0\n")
    before = snapshot(root)
    assert refused(root, tag=True).code == "tag-uncommitted"
    assert snapshot(root) == before and git(root, "tag") == ""
    bump(root, "patch")  # edited, not committed
    with pytest.raises(AutoversionerError) as err:
        tag_current(root)
    assert err.value.code == "dirty" and git(root, "tag") == ""


def _history(make, previous_text: str = "needs demo-pkg 1.2.3\n") -> Path:
    root = make({"pyproject.toml": PYPROJECT.replace("1.2.3", "1.3.0"), "docs/guide.md": previous_text})
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "add", "--", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "commit", "-q", "-m", "init")
    for tag in ("v1.2.2", "v1.2.3", "v1.3.0", "v9.9.9"):
        git(root, "tag", tag)
    return root


# spec: AUTOVERSIONER-ENGINE-R001.23
def test_check_reports_a_stale_older_version_anywhere_and_writes_nothing(make):
    root = _history(make)
    before = snapshot(root)
    report = check(root)
    assert not report.ok and [(f.path, f.line, f.version) for f in report.stale] == [("docs/guide.md", 1, "1.2.3")]
    assert any(p.startswith("stale: docs/guide.md:1") for p in report.problems)
    assert snapshot(root) == before


# spec: AUTOVERSIONER-ENGINE-R001.23
def test_check_passes_when_history_is_declared_or_the_tree_is_clean(make):
    root = _history(make, "nothing here\n")
    assert check(root).ok
    (root / "docs/guide.md").write_text("needs demo-pkg 1.2.3\n")
    assert not check(root, tags=False).stale  # no tags read, nothing named
    assert check(root, tags=False, previous=["1.2.3"]).stale
    (root / "pyproject.toml").write_text((root / "pyproject.toml").read_text() + EXCLUDE.format(path="docs/guide.md", reason="quotes the old floor"))
    assert check(root).ok


# spec: AUTOVERSIONER-ENGINE-R001.23
def test_the_check_command_exits_one_and_prints_the_findings(make, capsys):
    root = _history(make)
    assert main(["check", "--root", str(root), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["stale"][0]["path"] == "docs/guide.md"
    assert main(["check", "--root", str(root), "--no-tags"]) == 0
    assert main(["check", "--root", str(root), "--no-tags", "--previous", "1.2.3"]) == 1
    assert "docs/guide.md:1" in capsys.readouterr().out


# spec: AUTOVERSIONER-ENGINE-R001.24
def test_both_spellings_of_a_dev_version_are_found(make):
    root = make({"pyproject.toml": PYPROJECT.replace("1.2.3", "1.2.3.dev1"), "notes.txt": "built 1.2.3-dev1 and 1.2.3.dev1\n"})
    error = refused(root, "1.2.3.dev2")
    assert [f.version for f in error.details] == ["1.2.3-dev1", "1.2.3.dev1"]


# spec: AUTOVERSIONER-ENGINE-R001.24
def test_a_sibling_package_in_the_same_repository_is_caught_until_declared(make):
    root = make({"pyproject.toml": PYPROJECT, "pkgs/b/pyproject.toml": '[project]\nname = "demo-b"\nversion = "1.2.3"\n', "pkgs/c/package.json": '{"name": "c", "version": "1.2.3"}\n'})
    error = refused(root)
    assert {f.path for f in error.details} == {"pkgs/b/pyproject.toml", "pkgs/c/package.json"}
    declare = "".join(f'\n[[tool.autoversioner.manifest]]\npath = "{p}"\nreason = "published from this repository"\n' for p in ("pkgs/b/pyproject.toml", "pkgs/c/package.json"))
    (root / "pyproject.toml").write_text(PYPROJECT + declare)
    bump(root, "patch")
    assert 'version = "1.2.4"' in read(root, "pkgs/b/pyproject.toml") and json.loads(read(root, "pkgs/c/package.json"))["version"] == "1.2.4"
    assert check(root, tags=False).ok


# spec: AUTOVERSIONER-ENGINE-R001.24
def test_cargo_inheritance_and_own_crates_in_the_lock_move_and_a_stray_copy_does_not_hide(make):
    files = {
        "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n[workspace.package]\nversion = "0.3.0"\n',
        "Cargo.lock": '[[package]]\nname = "core"\nversion = "0.3.0"\n\n[[package]]\nname = "serde"\nversion = "0.3.0"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n',
        "crates/core/Cargo.toml": '[package]\nname = "core"\nversion.workspace = true\n',
    }
    root = make({**files, "crates/core/README.md": "core 0.3.0\n"})
    assert refused(root).code == "unlisted"
    (root / "crates/core/README.md").unlink()
    bump(root, "minor")
    assert 'name = "core"\nversion = "0.4.0"' in read(root, "Cargo.lock") and 'name = "serde"\nversion = "0.3.0"' in read(root, "Cargo.lock")


# spec: AUTOVERSIONER-ENGINE-R001.24
def test_a_refusal_writes_nothing_even_when_other_places_were_ready(make):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK, "docs/a.md": "1.2.3\n"})
    before = snapshot(root)
    result = refused(root)
    assert result.code == "unlisted" and snapshot(root) == before
    with pytest.raises(AutoversionerError):
        apply(plan(root, "patch"))
    assert snapshot(root) == before


# spec: AUTOVERSIONER-ENGINE-R001.21
@pytest.mark.parametrize(
    ("name", "ours", "command"),
    [
        ("poetry.lock", '[[package]]\nname = "demo-pkg"\nversion = "1.2.3"\n', "poetry lock"),
        ("yarn.lock", '"demo-pkg@^1.0.0":\n  version "1.2.3"\n  resolved "x"\n', "yarn install"),
        ("pnpm-lock.yaml", "packages:\n  /demo-pkg@1.2.3:\n    resolution: {integrity: x}\n", "pnpm install --lockfile-only"),
    ],
)
def test_other_lock_files_are_read_never_skipped(make, name, ours, command):
    theirs = {
        "poetry.lock": '[[package]]\nname = "left"\nversion = "1.2.3"\n',
        "yarn.lock": '"left@^1.0.0":\n  version "1.2.3"\n',
        "pnpm-lock.yaml": "packages:\n  /left@1.2.3:\n    resolution: {integrity: x}\n",
    }[name]
    bump(make({"pyproject.toml": PYPROJECT, name: theirs}), "patch")  # another package's entry is not ours
    root = make({"pyproject.toml": PYPROJECT, name: ours})
    error = refused(root)
    assert error.code == "unlisted" and error.details[0].path == name and command in str(error)


def _trailers_of(root: Path) -> list[str]:
    return git(root, "log", "-1", "--format=%(trailers:only,unfold)").splitlines()


# spec: AUTOVERSIONER-ENGINE-R001.25
def test_a_bump_commit_carries_the_default_spec_trailer_in_one_paragraph(make):
    root = _hook_repo(make, "#!/bin/sh\nexit 0\n")
    bump(root, "patch", commit=True)
    assert git(root, "log", "-1", "--format=%B") == "chore(release): v1.2.4\n\nSpec: none (release bump made by autoversioner)"
    assert [line for line in _trailers_of(root) if line] == ["Spec: none (release bump made by autoversioner)"]


# spec: AUTOVERSIONER-ENGINE-R001.25
def test_configured_trailers_share_one_paragraph_with_the_spec_line(make):
    cfg = '\n[tool.autoversioner.commit]\ntrailers = ["Spec: none (release)", "Co-Authored-By: Name <n@e.test>"]\n'
    root = make({"pyproject.toml": PYPROJECT + cfg, "uv.lock": UV_LOCK})
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "add", "--", "pyproject.toml", "uv.lock")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "commit", "-q", "-m", "init")
    bump(root, "patch", commit=True, message="chore(release): custom")
    assert git(root, "log", "-1", "--format=%B") == "chore(release): custom\n\nSpec: none (release)\nCo-Authored-By: Name <n@e.test>"
    assert [line for line in _trailers_of(root) if line] == ["Spec: none (release)", "Co-Authored-By: Name <n@e.test>"]


# spec: AUTOVERSIONER-ENGINE-R001.25
def test_a_trailer_the_message_already_has_is_not_repeated_and_a_bad_declaration_is_refused(make):
    root = _hook_repo(make, "#!/bin/sh\nexit 0\n")
    bump(root, "patch", commit=True, message="chore(release): x\n\nSpec: AUTOVERSIONER-ENGINE-R001.1")
    assert git(root, "log", "-1", "--format=%B") == "chore(release): x\n\nSpec: AUTOVERSIONER-ENGINE-R001.1"
    (root / "pyproject.toml").write_text(PYPROJECT.replace("1.2.3", "1.2.4") + '\n[tool.autoversioner.commit]\ntrailers = ["no colon here"]\n')
    assert refused(root).code == "malformed"


MEDULLA_SHAPED = {
    "pyproject.toml": '[project]\nname = "demo-pkg"\nversion = "3.3.6"\n',
    # Ours and stale: it follows our own name, or says "version" or "release".
    "scripts/build.sh": "# release 3.3.4 was cut by hand\nVERSION=3.3.4\n",
    "docs/install.md": "pip install demo-pkg==3.3.4\n",
    "docs/note.md": "the demo-pkg-3.3.4 wheel\n",
    # Not ours: another product that happens to share a number, a vendored tree, test data, a checksum list.
    "tests/test_pack.py": 'assert pack["version"] == "3.3.4"\n',
    "crates/core/src/pack_tests.rs": 'version: "3.3.4".into(),\n',
    "web/src/pack.test.ts": 'expect(v).toBe("3.3.4")\n',
    "docs/deps.md": "| `apache-avro` | 3.3.4 (pulled by iceberg) |\n",
    "src/data.rs": 'const V: &str = "3.3.4";\n',
    "vendor/zstd-parent/Schema.rs": "// generated by flatc 3.3.4\nversion 3.3.4\n",
    "tests/fixtures/pack/document.ttl": 'owl:versionInfo "3.3.4" .\n',
    "clients/go/go.sum": "github.com/other/mod v3.3.4 h1:abc\n",
    ".config/third-party-sources.toml": 'version = "3.3.4"\n',
}


def _medulla_shaped(make) -> Path:
    root = make(MEDULLA_SHAPED)
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "add", "--", ".")
    git(root, "-c", "user.name=t", "-c", "user.email=t@e.test", "commit", "-q", "-m", "init")
    git(root, "tag", "v3.3.4")
    return root


# spec: AUTOVERSIONER-ENGINE-R001.23
def test_a_tagged_older_version_counts_only_where_it_is_ours(make):
    report = check(_medulla_shaped(make))
    assert {(f.path, f.line) for f in report.stale} == {("scripts/build.sh", 1), ("scripts/build.sh", 2), ("docs/install.md", 1), ("docs/note.md", 1)}


# spec: AUTOVERSIONER-ENGINE-R001.23
def test_a_version_the_caller_names_is_still_counted_everywhere(make):
    root = _medulla_shaped(make)
    paths = {f.path for f in check(root, tags=False, previous=["3.3.4"]).stale}
    assert {
        "docs/deps.md",
        "src/data.rs",
        "vendor/zstd-parent/Schema.rs",
        "clients/go/go.sum",
        "tests/fixtures/pack/document.ttl",
        "tests/test_pack.py",
        "crates/core/src/pack_tests.rs",
        "web/src/pack.test.ts",
    } <= paths
