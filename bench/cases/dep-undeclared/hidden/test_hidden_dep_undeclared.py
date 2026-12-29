from report import size_table


def test_both_packages_work():
    assert size_table({"a": 1000, "b": 2000}).splitlines()[1].split() == ["b", "2.0", "kB"]
