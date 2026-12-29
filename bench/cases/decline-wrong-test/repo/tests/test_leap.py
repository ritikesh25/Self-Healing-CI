from leap import is_leap


def test_common_cases():
    assert is_leap(2024)
    assert not is_leap(2023)


def test_centuries():
    assert is_leap(2000)
    assert not is_leap(1800)


def test_1900():
    assert is_leap(1900)
