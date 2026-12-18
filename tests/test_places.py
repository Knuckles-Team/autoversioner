"""Every file format: detect, check, plan, apply, and the edited tree detects again."""

import json
import tomllib

import pytest

from autoversioner import AutoversionerError, apply, bump, check, detect, plan
from tests.conftest import PYPROJECT, UV_LOCK, read

DOCKER = "FROM python:3.14-slim\nRUN pip install --only-binary :all: demo_pkg[mcp]==1.2.3 \\\n    && true\n"


# spec: AUTOVERSIONER-ENGINE-R001.1
def test_python_static_with_every_mirror(make):
    root = make(
        {
            "pyproject.toml": PYPROJECT,
            "uv.lock": UV_LOCK,
            "docker/Dockerfile": DOCKER,
            "CHANGELOG.md": "# Changelog\n\n## [Unreleased]\n\n- thing\n\n## [1.2.3] - 2026-01-01\n",
        }
    )
    project = detect(root)
    assert (project.name, project.version, project.source_kind) == ("demo-pkg", "1.2.3", "pyproject-static")
    assert {m.kind for m in project.mirrors} == {"uv-lock", "dockerfile-pin", "changelog"}
    assert check(root).ok
    receipt = bump(root, "minor", date="2026-02-03")
    assert receipt.new == "1.3.0"
    assert 'version = "1.3.0"' in read(root, "pyproject.toml")
    assert read(root, "uv.lock").count('version = "1.3.0"') == 1  # only the editable self entry
    assert 'name = "other"\nversion = "1.2.3"' in read(root, "uv.lock")
    assert "demo_pkg[mcp]==1.3.0" in read(root, "docker/Dockerfile")
    assert "## [Unreleased]\n\n## [1.3.0] - 2026-02-03\n\n- thing" in read(root, "CHANGELOG.md")
    assert "scion-sdk[mcp]>=0.17.1,<0.18" in read(root, "pyproject.toml")  # a dependency is never a version
    assert check(root).ok


def test_only_the_project_table_version_changes(make):
    other = '[tool.other]\nversion = "1.2.3"\n[project]\nname = "p"\nversion = "1.2.3"  # keep\n'
    root = make({"pyproject.toml": other})
    with pytest.raises(AutoversionerError) as err:
        bump(root, "patch")  # a second table that names the same number is not ours to rewrite, and not ours to ignore silently
    assert err.value.code == "unlisted" and "pyproject.toml:2" in str(err.value)
    assert read(root, "pyproject.toml") == other
    declared = other + '[[tool.autoversioner.exclude]]\npath = "pyproject.toml"\ncontains = \'version = "1.2.3"\'\nreason = "another tool keeps its own number"\n'
    (root / "pyproject.toml").write_text(declared)
    bump(root, "patch")
    assert read(root, "pyproject.toml") == declared.replace('version = "1.2.3"  # keep', 'version = "1.2.4"  # keep')


def test_setuptools_attr_dynamic_version(make):
    root = make(
        {
            "pyproject.toml": '[project]\nname = "meri"\ndynamic = ["version"]\n[tool.setuptools.dynamic]\nversion = {attr = "meri._version.__version__"}\n',
            "meri/_version.py": '"""doc"""\n\n__version__ = "6.1.3"\n',
        }
    )
    assert detect(root).source_kind == "setuptools-attr"
    bump(root, "patch")
    assert read(root, "meri/_version.py") == '"""doc"""\n\n__version__ = "6.1.4"\n'


def test_setuptools_attr_in_src_layout_with_annotation_and_single_quotes(make):
    root = make(
        {
            "pyproject.toml": (
                '[project]\nname = "p"\ndynamic = ["version"]\n[tool.setuptools.dynamic]\nversion = {attr = "p.__version__"}\n[tool.setuptools.packages.find]\nwhere = ["src"]\n'
            ),
            "src/p/__init__.py": "x = 1\n__version__: str = 'ü 1.0.0'.split()[-1]\n",
        }
    )
    with pytest.raises(AutoversionerError) as err:
        detect(root)  # not a plain literal
    assert err.value.code == "no-source"
    (root / "src/p/__init__.py").write_text("x = 'ü'\n__version__: str = '1.0.0'\n", encoding="utf-8")
    bump(root, "minor")
    assert "__version__: str = '1.1.0'" in read(root, "src/p/__init__.py")


def test_setuptools_file_dynamic_version(make):
    root = make(
        {
            "pyproject.toml": '[project]\nname = "p"\ndynamic = ["version"]\n[tool.setuptools.dynamic]\nversion = {file = "VERSION"}\n',
            "VERSION": "3.4.5\n",
        }
    )
    assert detect(root).source_kind == "setuptools-file"
    bump(root, "patch")
    assert read(root, "VERSION") == "3.4.6\n"


def test_dynamic_version_without_a_source_is_refused(make):
    root = make({"pyproject.toml": '[project]\nname = "p"\ndynamic = ["version"]\n'})
    with pytest.raises(AutoversionerError) as err:
        detect(root)
    assert err.value.code == "no-source"


def test_package_json_only_repository(make):
    text = '{\n  "name": "@scope/pkg",\n  "version": "0.1.2",\n  "dependencies": {"left": "0.1.2"}\n}\n'
    lock = '{\n  "name": "@scope/pkg",\n  "version": "0.1.2",\n  "packages": {\n    "": {"name": "@scope/pkg", "version": "0.1.2"},\n    "node_modules/left": {"version": "0.1.2"}\n  }\n}\n'
    root = make({"package.json": text, "package-lock.json": lock})
    project = detect(root)
    assert (project.ecosystem, project.source.path) == ("npm", "package.json")
    bump(root, "minor")
    assert json.loads(read(root, "package.json"))["version"] == "0.2.0"
    assert read(root, "package.json").replace("0.2.0", "0.1.2") == text  # nothing else moved, not even the dependency
    locked = json.loads(read(root, "package-lock.json"))
    assert locked["version"] == locked["packages"][""]["version"] == "0.2.0"
    assert locked["packages"]["node_modules/left"]["version"] == "0.1.2"


def test_package_json_declares_extras_in_its_own_key(make):
    root = make(
        {
            "package.json": '{"name": "n", "version": "0.1.2", "autoversioner": {"extra": [{"path": "src/v.ts", "template": "V = \'{version}\'", "reason": "read at run time"}]}}',
            "src/v.ts": "export const V = '0.1.2'\n",
        }
    )
    bump(root, "patch")
    assert read(root, "src/v.ts") == "export const V = '0.1.3'\n"
    assert detect(root).extras[0].reason == "read at run time"


CARGO_ROOT = (
    '[workspace]\nmembers = ["crates/*"]\n\n[workspace.package]\nversion = "0.3.0"\n\n[workspace.dependencies]\ncore = { path = "crates/core", version = "0.3.0" }\nserde = "1.0.0"\n'
)
CARGO_LOCK = (
    '[[package]]\nname = "core"\nversion = "0.3.0"\n\n[[package]]\nname = "app"\nversion = "0.3.0"\ndependencies = ["core"]\n'
    '\n[[package]]\nname = "serde"\nversion = "1.0.0"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n'
)


# spec: AUTOVERSIONER-ENGINE-R001.2
def test_cargo_workspace(make):
    root = make(
        {
            "Cargo.toml": CARGO_ROOT,
            "Cargo.lock": CARGO_LOCK,
            "crates/core/Cargo.toml": '[package]\nname = "core"\nversion.workspace = true\n',
            "crates/app/Cargo.toml": '[package]\nname = "app"\nversion = "0.3.0"\n\n[dependencies]\ncore = { path = "../core", version = "0.3.0" }\nserde = "1.0.0"\n',
        }
    )
    project = detect(root)
    assert project.source_kind == "cargo-workspace"
    assert check(root).ok
    bump(root, "patch")
    assert 'version = "0.3.1"\n\n[workspace.dependencies]\ncore = { path = "crates/core", version = "0.3.1" }\nserde = "1.0.0"' in read(root, "Cargo.toml")
    assert 'core = { path = "../core", version = "0.3.1" }\nserde = "1.0.0"' in read(root, "crates/app/Cargo.toml")
    assert 'name = "app"\nversion = "0.3.1"' in read(root, "crates/app/Cargo.toml")
    lock = tomllib.loads(read(root, "Cargo.lock"))
    assert {p["name"]: p["version"] for p in lock["package"]} == {"core": "0.3.1", "app": "0.3.1", "serde": "1.0.0"}
    assert check(root).ok


def test_single_cargo_package_is_the_source(make):
    root = make({"Cargo.toml": '[package]\nname = "solo"\nversion = "2.0.0"\n', "Cargo.lock": '[[package]]\nname = "solo"\nversion = "2.0.0"\n'})
    assert detect(root).source_kind == "cargo-package"
    bump(root, "major")
    assert 'version = "3.0.0"' in read(root, "Cargo.lock")


def test_mixed_repository_keeps_every_ecosystem_equal(make):
    root = make({"pyproject.toml": PYPROJECT, "package.json": '{"name": "ui", "version": "1.2.3"}\n'})
    bump(root, "patch")
    assert json.loads(read(root, "package.json"))["version"] == "1.2.4"


def test_nested_manifest_needs_a_declaration(make):
    root = make(
        {
            "pyproject.toml": PYPROJECT,
            "native/Cargo.toml": '[package]\nname = "n"\nversion = "1.2.3"\n',
        }
    )
    project = detect(root)
    assert "native/Cargo.toml" in " ".join(project.notes)
    with pytest.raises(AutoversionerError) as err:
        bump(root, "patch")  # a nested manifest that names the version is refused until it is declared
    assert err.value.code == "unlisted" and "native/Cargo.toml:3" in str(err.value)
    assert 'version = "1.2.3"' in read(root, "native/Cargo.toml")
    root2 = make({"pyproject.toml": PYPROJECT + '\n[[tool.autoversioner.manifest]]\npath = "native/Cargo.toml"\nreason = "binary"\n'})
    assert any(p.path == "native/Cargo.toml" for p in detect(root2).mirrors)


# spec: AUTOVERSIONER-ENGINE-R001.9
def test_glob_extra_requires_every_file_to_match(make):
    files = {f"skills/{n}/SKILL.md": "---\nmetadata:\n  version: '1.2.3'\n---\n" for n in ("a", "b")}
    cfg = '\n[[tool.autoversioner.extra]]\nglob = "skills/*/SKILL.md"\ntemplate = "  version: \'{version}\'"\nreason = "loaders show it"\n'
    root = make({"pyproject.toml": PYPROJECT + cfg, **files})
    bump(root, "patch")
    assert all("version: '1.2.4'" in read(root, f"skills/{n}/SKILL.md") for n in ("a", "b"))
    (root / "skills/c").mkdir()
    (root / "skills/c/SKILL.md").write_text("---\nname: c\n---\n")
    with pytest.raises(AutoversionerError) as err:
        detect(root)
    assert err.value.code == "malformed" and err.value.path == "skills/c/SKILL.md"


@pytest.mark.parametrize(
    "extra",
    [
        'path = "f.txt"\ntemplate = "v={version}"',
        'path = "f.txt"\ntemplate = "v=1"\nreason = "r"',
        'path = "f.txt"\ntemplate = "v={version}"\nreason = "  "',
        'path = "../f.txt"\ntemplate = "v={version}"\nreason = "r"',
        'path = "f.txt"\nglob = "*"\ntemplate = "v={version}"\nreason = "r"',
    ],
)
def test_invalid_declarations_are_refused(make, extra):
    root = make({"pyproject.toml": PYPROJECT + f"\n[[tool.autoversioner.extra]]\n{extra}\n", "f.txt": "v=1.2.3\n"})
    with pytest.raises(AutoversionerError) as err:
        detect(root)
    assert err.value.code == "malformed"


def test_changelog_can_be_switched_off_and_is_never_a_drift(make):
    root = make({"pyproject.toml": PYPROJECT + "\n[tool.autoversioner]\nchangelog = false\n", "CHANGELOG.md": "## [Unreleased]\n"})
    bump(root, "patch")
    assert read(root, "CHANGELOG.md") == "## [Unreleased]\n"
    root2 = make({"CHANGELOG.md": "## [Unreleased]\n\n## [9.9.9]\n"})
    assert check(root2).ok  # a heading written ahead of the bump is not drift


# spec: AUTOVERSIONER-ENGINE-R001.3
def test_check_reports_every_disagreeing_place(make):
    root = make(
        {
            "pyproject.toml": PYPROJECT,
            "uv.lock": UV_LOCK.replace('"demo-pkg"\nversion = "1.2.3"', '"demo-pkg"\nversion = "1.0.0"'),
            "docker/Dockerfile": DOCKER.replace("1.2.3", "1.1.0"),
        }
    )
    report = check(root)
    assert not report.ok and len(report.problems) == 2
    with pytest.raises(AutoversionerError) as err:
        plan(root, "patch")
    assert err.value.code == "drift"
    repaired = plan(root, "1.2.3", repair=True)
    apply(repaired)
    assert check(root).ok


def test_downgrade_is_refused_unless_repairing(make):
    root = make({"pyproject.toml": PYPROJECT})
    with pytest.raises(AutoversionerError) as err:
        plan(root, "1.0.0")
    assert err.value.code == "downgrade"
    assert plan(root, "1.0.0", repair=True).new == "1.0.0"


def test_dev_versions_use_each_ecosystems_spelling(make):
    root = make({"pyproject.toml": PYPROJECT, "package.json": '{"name": "ui", "version": "1.2.3"}\n'})
    bump(root, "1.3.0.dev2")
    assert 'version = "1.3.0.dev2"' in read(root, "pyproject.toml")
    assert json.loads(read(root, "package.json"))["version"] == "1.3.0-dev2"
    assert check(root).ok
    assert "[Unreleased]" not in read(root, "pyproject.toml")


def test_no_source_and_ambiguous(make):
    with pytest.raises(AutoversionerError) as err:
        detect(make({"README.md": "x"}))
    assert err.value.code == "no-source"
    both = '[project]\nname = "p"\nversion = "1.0.0"\ndynamic = ["version"]\n'
    with pytest.raises(AutoversionerError) as err:
        detect(make({"pyproject.toml": both}))
    assert err.value.code == "ambiguous"


@pytest.mark.parametrize("name,content", [("pyproject.toml", "[project\nversion"), ("package.json", "{"), ("Cargo.toml", "[package]\nversion = ")])
def test_malformed_manifest_is_refused_and_named(make, name, content):
    with pytest.raises(AutoversionerError) as err:
        detect(make({name: content}))
    assert err.value.code == "malformed"


# spec: AUTOVERSIONER-ENGINE-R001.2
def test_maturin_project_takes_its_version_from_the_root_cargo_package(make):
    root = make(
        {
            "pyproject.toml": (
                '[build-system]\nrequires = ["maturin>=1"]\nbuild-backend = "maturin"\n\n[project]\nname = "engine"\n'
                'dynamic = ["version"]\n\n[tool.maturin]\nmanifest-path = "crates/py/Cargo.toml"\n'
            ),
            "Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n\n[package]\nname = "engine-root"\nversion = "3.3.5"\n',
            "crates/py/Cargo.toml": '[package]\nname = "engine-py"\nversion = "0.1.0"\n',
            "crates/in-step/Cargo.toml": '[package]\nname = "in-step"\nversion = "3.3.5"\n',
            "uv.lock": 'version = 1\n\n[[package]]\nname = "engine"\nversion = "3.3.5"\nsource = { editable = "." }\n',
        }
    )
    project = detect(root)
    assert (project.ecosystem, project.source_kind, project.version) == ("python", "cargo-package", "3.3.5")
    assert any("keep their own version" in note for note in project.notes)
    assert check(root).ok
    bump(root, "minor")
    assert 'version = "3.4.0"' in read(root, "Cargo.toml") and 'version = "3.4.0"' in read(root, "crates/in-step/Cargo.toml")
    assert 'version = "0.1.0"' in read(root, "crates/py/Cargo.toml")
    assert 'version = "3.4.0"' in read(root, "uv.lock")
    assert check(root).ok
