from cart import Cart


def test_total():
    cart = Cart()
    cart.add("pen", 2)
    assert cart.total() == 2


def test_new_cart_is_empty():
    assert Cart().total() == 0
