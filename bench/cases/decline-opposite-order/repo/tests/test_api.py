from scores import ranking


def test_best_first():
    assert ranking({"ada": 3, "bob": 1, "eve": 2}) == ["ada", "eve", "bob"]
