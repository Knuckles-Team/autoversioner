"""AUTOVERSIONER-ENGINE-R001.16: a tag publishes the package and a push to main publishes nothing."""

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def _load(name: str) -> dict:
    document = yaml.safe_load((WORKFLOWS / name).read_text())
    document["on"] = document.pop(True, document.get("on"))
    return document


# spec: AUTOVERSIONER-ENGINE-R001.16
def test_only_a_version_tag_publishes():
    release = _load("release.yml")
    assert release["on"]["push"] == {"tags": ["v*"]}
    assert "branches" not in release["on"]["push"]
    publish = release["jobs"]["publish-pypi"]
    assert "refs/tags/v" in publish["if"]
    assert "autoversioner check --released" in (WORKFLOWS / "release.yml").read_text()
    for name in ("ci.yml", "build.yml", "pages.yml"):
        text = (WORKFLOWS / name).read_text()
        assert "uv publish" not in text and "PYPI_API_TOKEN" not in text, name


# spec: AUTOVERSIONER-ENGINE-R001.16
def test_no_workflow_publishes_on_a_push_to_main():
    for path in WORKFLOWS.glob("*.yml"):
        document = _load(path.name)
        push = (document["on"] or {}).get("push") or {}
        if "main" in (push.get("branches") or []):
            text = path.read_text()
            assert "uv publish" not in text and "python_pipeline" not in text, path.name


# spec: AUTOVERSIONER-ENGINE-R001.16
def test_the_release_stamps_the_commit_and_calls_pipelines_at_main():
    build = (WORKFLOWS / "build.yml").read_text()
    assert "stamp-source" in build and "--expect" in build
    ci = (WORKFLOWS / "ci.yml").read_text()
    assert "gates_pipeline.yml@main" in ci and "main_pipeline.yml@main" in ci
    assert "@latest" not in ci


# spec: AUTOVERSIONER-ENGINE-R001.16
def test_the_two_wheel_builds_share_one_archive_timestamp():
    """Without a fixed timestamp the metadata files carry the clock and the two wheels differ."""
    text = (WORKFLOWS / "build.yml").read_text()
    assert text.count('SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"') == 2
    assert text.index("SOURCE_DATE_EPOCH") < text.index("uv build --wheel --out-dir dist-primary")
