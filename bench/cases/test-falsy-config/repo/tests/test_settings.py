from settings import DEFAULTS, merge


def test_zero_retries():
    assert merge({"retries": 0})["retries"] == 0


def test_defaults():
    assert merge({}) == DEFAULTS
