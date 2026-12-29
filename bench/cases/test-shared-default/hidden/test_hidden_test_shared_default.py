from cart import Cart


def test_two_carts_are_independent():
    first, second = Cart(), Cart()
    first.add("a", 1)
    assert second.items == []


def test_the_callers_list_is_not_changed():
    mine = [("a", 1)]
    Cart(mine).add("b", 2)
    assert mine == [("a", 1)]


def test_given_items_are_kept():
    assert Cart([("a", 1)]).total() == 1
