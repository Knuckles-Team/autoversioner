import random
import tomllib

import pytest

from autoversioner import AutoversionerError, tomltext

DOC = '''# head
[project]
name = "x"  # name
version = "1.2.3"
dependencies = [
  "a>=1", # [comment]
  "b",
]
[[tool.t]]
k = {a = [1, 2], b = """q
]
"""}
[[tool.t]]
k = 'z'
'''


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_scan_finds_values_with_either_line_ending(eol):
    text = DOC.replace("\n", eol)
    tables, entries = tomltext.scan(text)
    by_key = [(e.full_key, e.table.index if e.table else None) for e in entries]
    assert (("project", "version"), 0) in by_key
    assert (("tool", "t", "k"), 1) in by_key
    version = next(e for e in entries if e.full_key == ("project", "version"))
    assert tomltext.string_value(text, version)[2] == "1.2.3"
    deps = next(e for e in entries if e.full_key == ("project", "dependencies"))
    assert [s[2] for s in tomltext.array_strings(text, deps)] == ["a>=1", "b"]
    assert [t.path for t in tables] == [("project",), ("tool", "t"), ("tool", "t")]


def test_every_entry_span_re_parses_as_the_same_value():
    rng = random.Random(3)
    for _ in range(200):
        name = "".join(rng.choice("abc-_") for _ in range(5)) or "k"
        value = f"{rng.randint(0, 9)}.{rng.randint(0, 9)}.{rng.randint(0, 9)}"
        quote = rng.choice(['"', "'"])
        text = f"[t]\n{name} = {quote}{value}{quote}  # c\n[u]\nz = [1,\n 2]\n"
        _, entries = tomltext.scan(text)
        entry = next(e for e in entries if e.key == (name,))
        assert tomltext.string_value(text, entry) == (entry.start + 1, entry.end - 1, value)
        assert tomllib.loads(text)["t"][name] == value


@pytest.mark.parametrize("bad", ["[a\nb = 1", 'a = "x', "a = ", "a = [1, 2", 'a "x"', "[a]\nb = 1 junk"])
def test_malformed_toml_is_refused(bad):
    with pytest.raises(AutoversionerError) as err:
        tomltext.scan(bad)
    assert err.value.code == "malformed"


def test_validate_names_the_file():
    with pytest.raises(AutoversionerError) as err:
        tomltext.validate("a = ", "pyproject.toml")
    assert err.value.path == "pyproject.toml"
