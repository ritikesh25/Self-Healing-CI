from shipping import shipping_cents


def test_prices():
    assert shipping_cents(1000, "IN") == 5000
    assert shipping_cents(1000, "DE") == 20000


def test_free_from_the_limit():
    assert shipping_cents(100000, "IN") == 0
