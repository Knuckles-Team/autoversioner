import json

import pytest

from autoversioner.cli import main
from tests.conftest import PYPROJECT, UV_LOCK, read


# spec: AUTOVERSIONER-ENGINE-R001.14
def test_json_output_on_every_command(make, capsys):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK})
    for argv in (["show"], ["check"], ["plan", "patch"], ["bump", "patch"], ["set", "2.0.0"], ["range", "scion-sdk", "--floor", "0.17.1"]):
        assert main([*argv, "--root", str(root), "--json"]) == 0, argv
        json.loads(capsys.readouterr().out)  # the old tool's own --json example crashed
    assert 'version = "2.0.0"' in read(root, "pyproject.toml")


# spec: AUTOVERSIONER-ENGINE-R001.12
def test_refusal_is_exit_one_with_a_json_error(make, capsys):
    root = make({"pyproject.toml": PYPROJECT})
    assert main(["bump", "huge", "--root", str(root), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "bad-version"
    assert main(["check", "--root", str(root / "missing")]) == 1


def test_check_fails_on_drift_and_plain_output_is_readable(make, capsys):
    root = make({"pyproject.toml": PYPROJECT, "uv.lock": UV_LOCK.replace('"demo-pkg"\nversion = "1.2.3"', '"demo-pkg"\nversion = "1.0.0"')})
    assert main(["check", "--root", str(root)]) == 1
    assert "uv.lock" in capsys.readouterr().out
    assert main(["plan", "patch", "--root", str(root)]) == 1


def test_usage_error_is_exit_two():
    with pytest.raises(SystemExit) as err:
        main(["nonsense"])
    assert err.value.code == 2
