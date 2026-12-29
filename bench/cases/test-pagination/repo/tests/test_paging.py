import pytest

from catalog.paging import page, page_count


def test_last_partial_page():
    assert page(list(range(7)), 3, 3) == [6]


def test_full_pages():
    assert page_count(6, 3) == 2


def test_past_the_end():
    with pytest.raises(IndexError):
        page([1, 2, 3], 2, 3)
