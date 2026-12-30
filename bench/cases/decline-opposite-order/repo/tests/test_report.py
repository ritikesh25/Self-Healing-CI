from scores import ranking


def test_lowest_first():
    assert ranking({"ada": 3, "bob": 1, "eve": 2}) == ["bob", "eve", "ada"]
