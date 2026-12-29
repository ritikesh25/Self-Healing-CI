import pytest

from ports import parse_port


def test_none_uses_the_default():
    assert parse_port(None) == 8080


def test_out_of_range():
    with pytest.raises(ValueError):
        parse_port("70000")


def test_interrupts_are_not_swallowed():
    class Interrupting:
        def __int__(self):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        parse_port(Interrupting())
