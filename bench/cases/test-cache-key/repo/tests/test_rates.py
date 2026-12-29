from rates import convert


def test_default_rate():
    assert convert(100) == 100


def test_other_rate():
    assert convert(100, rate=2) == 200
