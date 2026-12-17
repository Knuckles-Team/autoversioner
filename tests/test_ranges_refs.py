import json

import pytest

from autoversioner import AutoversionerError, admits, apply, contract_range, new_spec, plan_range, references, rewrite_requirement
from tests.conftest import read


@pytest.mark.parametrize(
    ("floor", "ceiling", "style", "expected"),
    [
        ("0.17.1", None, "pep440", ">=0.17.1,<0.18"),
        ("1.4.2", None, "pep440", ">=1.4.2,<2"),
        ("1.4.2", "3", "pep440", ">=1.4.2,<3"),
        ("1.4.2", None, "cargo", ">=1.4.2, <2"),
        ("1.4.2", None, "npm", ">=1.4.2 <2"),
        ("1.4.2.dev1", None, "npm", ">=1.4.2-dev1 <2"),
    ],
)
def test_contract_range(floor, ceiling, style, expected):
    assert contract_range(floor, ceiling, style) == expected


def test_breaking_override_and_bad_input():
    assert contract_range("1.4.2", breaking="minor") == ">=1.4.2,<1.5"
    for bad in (("1.2", None), ("1.2.3", "x"), ("1.2.3", None)):
        if bad[0] == "1.2.3" and bad[1] is None:
            with pytest.raises(AutoversionerError):
                contract_range("1.2.3", breaking="huge")
        else:
            with pytest.raises(AutoversionerError):
                contract_range(*bad)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("scion-sdk[mcp]>=0.16,<0.17", "scion-sdk[mcp]>=0.17.1,<0.18"),
        ("scion_sdk>=0.1; python_version>='3.12'", "scion_sdk>=0.17.1,<0.18; python_version>='3.12'"),
        ("scion-sdk", "scion-sdk>=0.17.1,<0.18"),
        ("scion-sdk==0.16.0  # pinned", "scion-sdk==0.17.1  # pinned"),
    ],
)
def test_rewrite_requirement(old, new):
    assert rewrite_requirement(old, "0.17.1") == new


FILES = {
    "pyproject.toml": (
        '[project]\nname = "c"\nversion = "1.0.0"\ndependencies = [\n  "scion-sdk[mcp]>=0.16.0,<0.17",\n  "other>=1",\n]\n'
        '[project.optional-dependencies]\nmcp = ["scion-sdk>=0.16.0,<0.17"]\n[dependency-groups]\n'
        'dev = ["scion-sdk==0.16.0", {include-group = "x"}]\n'
    ),
    "requirements.txt": "scion-sdk>=0.16.0,<0.17\nother==1\n",
    "Cargo.toml": (
        '[package]\nname = "c"\nversion = "1.0.0"\n[dependencies]\nscion-sdk = "0.16"\nother = { version = "1", features = ["x"] }\n[dev-dependencies.scion-sdk]\nversion = "0.16"\n'
    ),
    "package.json": '{"name": "c", "version": "1.0.0", "dependencies": {"scion-sdk": "^0.16.0", "local": "workspace:*"}, "devDependencies": {"scion-sdk": "0.16.0"}}\n',
}


# spec: AUTOVERSIONER-ENGINE-R001.10
def test_plan_range_rewrites_every_file_kind_and_only_that_dependency(make):
    root = make(FILES)
    result = plan_range(root, "scion-sdk", "0.17.1")
    assert result.kind == "range" and set(result.touched) == {"pyproject.toml", "requirements.txt", "Cargo.toml", "package.json"}
    apply(result)
    py = read(root, "pyproject.toml")
    assert py.count(">=0.17.1,<0.18") == 2 and '"scion-sdk==0.17.1"' in py and '"other>=1"' in py and "include-group" in py
    assert read(root, "requirements.txt") == "scion-sdk>=0.17.1,<0.18\nother==1\n"
    cargo = read(root, "Cargo.toml")
    assert 'scion-sdk = ">=0.17.1, <0.18"' in cargo and 'version = ">=0.17.1, <0.18"' in cargo and 'other = { version = "1", features = ["x"] }' in cargo
    pkg = json.loads(read(root, "package.json"))
    assert pkg["dependencies"] == {"scion-sdk": ">=0.17.1 <0.18", "local": "workspace:*"} and pkg["devDependencies"]["scion-sdk"] == "0.17.1"
    assert plan_range(root, "scion-sdk", "0.17.1").noop


def test_plan_range_skips_protocol_dependencies_and_refuses_unknown(make):
    root = make({"package.json": '{"name": "c", "version": "1.0.0", "dependencies": {"x": "workspace:*"}}'})
    result = plan_range(root, "x", "1.0.0")
    assert result.noop and "workspace" in result.skipped[0]
    with pytest.raises(AutoversionerError) as err:
        plan_range(root, "absent", "1.0.0")
    assert err.value.code == "no-dependency"


# spec: AUTOVERSIONER-ENGINE-R001.11
def test_references_lists_every_kind_read_only(make):
    root = make(
        {
            **FILES,
            "uv.lock": '[[package]]\nname = "scion-sdk"\nversion = "0.16.0"\n',
            "Cargo.lock": '[[package]]\nname = "scion-sdk"\nversion = "0.16.0"\n',
            "package-lock.json": '{"packages": {"": {"version": "1.0.0"}, "node_modules/scion-sdk": {"version": "0.16.0"}}}',
            "docker/Dockerfile": "RUN pip install scion-sdk[mcp]==0.16.0\n",
            ".github/workflows/ci.yml": "      - run: pip install scion-sdk>=0.16\n",
            "deploy/stack.yml": "services:\n  a:\n    image: registry.example/scion-sdk:0.16.0@sha256:" + "a" * 64 + "\n",
            "tests/fixtures/x/pyproject.toml": '[project]\ndependencies = ["scion-sdk>=1"]\n',
        }
    )
    before = {p: (root / p).read_bytes() for p in FILES}
    found = references(root, "scion-sdk")
    kinds = {(r.file, r.kind) for r in found}
    assert {
        ("pyproject.toml", "pyproject"),
        ("requirements.txt", "requirements"),
        ("uv.lock", "uv-lock"),
        ("package-lock.json", "package-lock"),
        ("Cargo.lock", "cargo-lock"),
        ("docker/Dockerfile", "dockerfile"),
        (".github/workflows/ci.yml", "workflow"),
        ("deploy/stack.yml", "image-pin"),
    } <= kinds
    assert not any(r.file.startswith("tests/") for r in found)
    lock = next(r for r in found if r.kind == "uv-lock")
    assert (lock.resolved, lock.specifier, lock.pinned) == ("0.16.0", "", True)
    pin = next(r for r in found if r.location == "dependency-groups.dev")
    assert (pin.resolved, pin.specifier) == ("0.16.0", "==0.16.0")
    ranged = next(r for r in found if r.location == "project.dependencies")
    assert ranged.resolved is None and ranged.line == 5 and ranged.to_dict()["package"] == "scion-sdk"
    assert {p: (root / p).read_bytes() for p in FILES} == before


@pytest.mark.parametrize(
    ("spec", "version", "eco", "expected"),
    [
        (">=0.17.1,<0.18", "0.17.9", "python", True),
        (">=0.17.1,<0.18", "0.18.0", "python", False),
        ("==1.2.*", "1.2.9", "python", True),
        ("~=1.4", "1.9.0", "python", True),
        ("~=1.4.2", "1.5.0", "python", False),
        ("!=1.0.0", "1.0.0", "python", False),
        ("", "9.9.9", "python", True),
        ("^1.2.3", "1.9.0", "rust", True),
        ("^0.2.3", "0.3.0", "rust", False),
        ("1.2", "1.9.0", "rust", True),
        ("^1.2.3", "2.0.0", "node", False),
        ("1.2.3", "1.2.3", "node", True),
        ("1.2.3", "1.2.4", "node", False),
        (">=1 <2", "1.5.0", "node", True),
        ("*", "3.0.0", "node", True),
    ],
)
def test_admits(spec, version, eco, expected):
    assert admits(spec, version, eco) is expected


def test_admits_refuses_nonsense():
    with pytest.raises(AutoversionerError):
        admits("not a spec", "1.0.0")


def test_new_spec():
    assert new_spec("==1.0.0", "1.2.0") == "==1.2.0"
    assert new_spec(">=1,<2", "1.2.0") == ">=1.2.0,<2"
    assert new_spec("^1.0.0", "1.2.0", "node") == ">=1.2.0 <2"
    assert new_spec("1.0.0", "1.2.0", "node") == "1.2.0"
