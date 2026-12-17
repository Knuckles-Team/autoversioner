"""AUTOVERSIONER-ENGINE-R001.13 and R001.15: the package is dependency-free and the console script enters the library."""

import ast
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "autoversioner"


@pytest.mark.spec("AUTOVERSIONER-ENGINE-R001.15")
def test_the_package_imports_only_the_standard_library():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert metadata["project"]["dependencies"] == []
    allowed = set(sys.stdlib_module_names) | {"autoversioner"}
    for path in PACKAGE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            for name in names:
                assert name.split(".")[0] in allowed, f"{path.name} imports {name}"


@pytest.mark.spec("AUTOVERSIONER-ENGINE-R001.15")
def test_no_network_or_cross_repository_call_exists():
    for path in PACKAGE.glob("*.py"):
        if path.name == "released.py":  # the one module that reads an index, and only when a caller asks for it
            continue
        source = path.read_text()
        for forbidden in ("urllib", "http.client", "socket", "requests"):
            assert forbidden not in source, f"{path.name} reaches the network"
    released = (PACKAGE / "released.py").read_text()
    assert "requests" not in released and "socket" not in released
    for caller in ("plan.py", "cli.py"):
        assert "http_fetch" not in (PACKAGE / caller).read_text(), "only released_versions reads an index"


@pytest.mark.spec("AUTOVERSIONER-ENGINE-R001.13")
def test_the_console_script_enters_the_library():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert metadata["project"]["scripts"]["autoversioner"] == "autoversioner.cli:main"
    module = (PACKAGE / "cli.py").read_text()
    assert "from autoversioner import apply, check, detect, plan, plan_range, released_versions, tag_current" in module
