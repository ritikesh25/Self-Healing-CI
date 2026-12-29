from handlers import build


def test_each_handler_keeps_its_name():
    handlers = build(["ada", "bob"])
    assert [handlers[n]() for n in ("ada", "bob")] == ["hello ada", "hello bob"]
