from report import size_table


def test_table():
    assert "1.0 MB" in size_table({"a.bin": 1_000_000})
