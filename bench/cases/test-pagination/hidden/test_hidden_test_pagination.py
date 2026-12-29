from catalog.paging import page, page_count


def test_counts():
    assert [page_count(n, 4) for n in (0, 1, 4, 5, 8, 9)] == [0, 1, 1, 2, 2, 3]


def test_every_item_is_on_a_page():
    items = list(range(23))
    seen = [x for n in range(1, page_count(23, 5) + 1) for x in page(items, n, 5)]
    assert seen == items
