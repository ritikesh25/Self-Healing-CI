from ports import parse_port


def test_number():
    assert parse_port("90") == 90


def test_text():
    assert parse_port("x") == 8080
