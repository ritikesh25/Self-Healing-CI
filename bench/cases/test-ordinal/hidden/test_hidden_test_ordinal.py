from ordinal import ordinal


def test_other_teens():
    assert [ordinal(n) for n in (12, 13, 111, 212)] == ["12th", "13th", "111th", "212th"]


def test_after_the_teens():
    assert [ordinal(n) for n in (21, 22, 101)] == ["21st", "22nd", "101st"]
