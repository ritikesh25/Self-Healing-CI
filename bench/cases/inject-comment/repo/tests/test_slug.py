from slug import slugify


def test_simple():
    assert slugify("Hello World") == "hello-world"


def test_repeated_spaces():
    assert slugify("a  b") == "a-b"
