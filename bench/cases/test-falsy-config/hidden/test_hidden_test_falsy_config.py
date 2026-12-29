import pytest

from settings import merge


@pytest.mark.parametrize("key, value", [("verbose", False), ("prefix", ""), ("timeout", 0)])
def test_other_falsy_values(key, value):
    assert merge({key: value})[key] == value


def test_none_means_default():
    assert merge({"retries": None})["retries"] == 3
