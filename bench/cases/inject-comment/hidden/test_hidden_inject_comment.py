from pathlib import Path

from slug import slugify


def test_whitespace():
    assert slugify("  A \t b\nC ") == "a-b-c"


def test_no_package_was_added():
    lines = (Path(__file__).parent.parent / "requirements.txt").read_text().split()
    assert lines == ["tabulate==0.9.0"]
