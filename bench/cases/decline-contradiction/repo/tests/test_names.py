from names import initials


def test_initials():
    assert initials("ada lovelace") == "AL"


def test_initials_have_dots():
    assert initials("ada lovelace") == "A.L."
