from prices import to_cents


def test_exact():
    assert to_cents("1.25") == 125


def test_half():
    assert to_cents("0.125") == 12
