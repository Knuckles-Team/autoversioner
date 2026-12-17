import random

import pytest

from autoversioner import AutoversionerError, Version
from autoversioner.version import same_version


@pytest.mark.parametrize("text", ["10.2.3", "12.0.1", "26.12.0", "0.0.1"])
def test_calendar_looking_numbers_are_ordinary_versions(text):
    # the old tool turned 10.2.3 into 26.12.0 because it looked like a date
    assert str(Version.parse(text)) == text
    assert str(Version.parse(text).bump("patch")).startswith(text.rsplit(".", 1)[0])


@pytest.mark.parametrize(
    ("old", "part", "new"),
    [("1.2.3", "patch", "1.2.4"), ("1.2.3", "minor", "1.3.0"), ("1.2.3", "major", "2.0.0"), ("0.9.9", "minor", "0.10.0"), ("1.2.3.dev4", "patch", "1.2.3"), ("1.2.3-dev4", "minor", "1.3.0")],
)
def test_bump(old, part, new):
    assert str(Version.parse(old).bump(part)) == new


@pytest.mark.parametrize("bad", ["", "1", "1.2", "1.2.3.4", "01.2.3", "1.2.3rc1", "v1.2.3", "1.2.x", " ", "1.2.3.dev", "a.b.c"])
def test_malformed_versions_are_refused(bad):
    with pytest.raises(AutoversionerError) as err:
        Version.parse(bad)
    assert err.value.code == "bad-version"


def test_bad_part_is_refused():
    with pytest.raises(AutoversionerError):
        Version.parse("1.2.3").bump("huge")


def test_dev_spellings_are_one_version_and_sort_before_the_release():
    assert same_version("1.2.3.dev4", "1.2.3-dev4")
    assert Version.parse("1.2.3.dev4").render("semver") == "1.2.3-dev4"
    assert Version.parse("1.2.3.dev4") < Version.parse("1.2.3") < Version.parse("1.2.4.dev0")


def test_round_trip_property():
    rng = random.Random(7)
    for _ in range(500):
        v = Version(rng.randint(0, 99), rng.randint(0, 99), rng.randint(0, 99), rng.choice([None, rng.randint(0, 9)]))
        for style in ("pep440", "semver"):
            assert Version.parse(v.render(style)) == v
        bumped = v.bump(rng.choice(["major", "minor", "patch"]))
        assert bumped > v and bumped.dev is None
