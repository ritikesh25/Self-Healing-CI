import pytest

from loader import load


def test_the_error_names_the_type():
    with pytest.raises(ValueError, match="list"):
        load("[]")
