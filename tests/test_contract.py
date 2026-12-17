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
    source = "\n".join(p.read_text() for p in PACKAGE.glob("*.py"))
    for forbidden in ("urllib", "http.client", "socket", "requests"):
        assert forbidden not in source


@pytest.mark.spec("AUTOVERSIONER-ENGINE-R001.13")
def test_the_console_script_enters_the_library():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert metadata["project"]["scripts"]["autoversioner"] == "autoversioner.cli:main"
    module = (PACKAGE / "cli.py").read_text()
    assert "from autoversioner import apply, check, detect, plan, plan_range, tag_current" in module


@pytest.mark.spec("AUTOVERSIONER-ENGINE-R001.16")
def test_the_documentation_site_uses_the_shared_shell():
    root = Path(__file__).resolve().parents[1]
    config = (root / "mkdocs.yml").read_text(encoding="utf-8")
    assert "current: \"autoversioner\"" in config
    workflow = (root / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "pages_pipeline.yml@main" in workflow
    assert "shared_theme_enabled: true" in workflow
