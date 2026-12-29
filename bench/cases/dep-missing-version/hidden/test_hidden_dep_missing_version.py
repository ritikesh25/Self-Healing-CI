from grid import grid


def test_rows():
    assert len(grid([[1, 2], [3, 4]]).splitlines()) >= 3
