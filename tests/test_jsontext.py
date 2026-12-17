import pytest

from autoversioner import AutoversionerError, jsontext


def test_paths_and_spans():
    text = '{\n  "name": "x",\n  "version": "1.0.0",\n  "dependencies": {"a": "^1"},\n  "list": ["q", {"k": "v"}]\n}\n'
    found = {s.path: s for s in jsontext.strings(text, "package.json")}
    assert found[("version",)].value == "1.0.0"
    assert text[found[("version",)].start : found[("version",)].end] == "1.0.0"
    assert found[("dependencies", "a")].value == "^1"
    assert found[("list", 1, "k")].value == "v"


def test_crlf_and_bom_and_escapes():
    text = '\ufeff{\r\n  "version": "1.0.0",\r\n  "d": "a\\"b"\r\n}\r\n'
    found = {s.path: s for s in jsontext.strings(text, "p.json")}
    assert found[("d",)].value == 'a"b'
    assert text[found[("version",)].start : found[("version",)].end] == "1.0.0"


@pytest.mark.parametrize("bad", ["{", '{"a": }', '{"a": "x",}', "[1,", ""])
def test_malformed_json_is_refused(bad):
    with pytest.raises(AutoversionerError) as err:
        jsontext.strings(bad, "p.json")
    assert err.value.code == "malformed"
