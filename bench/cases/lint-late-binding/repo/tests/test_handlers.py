from handlers import build


def test_single():
    assert build(["ada"])["ada"]() == "hello ada"
