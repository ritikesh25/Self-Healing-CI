from shipping import shipping_cents


def test_limit():
    assert shipping_cents(99999, "IN") == 5000
    assert shipping_cents(250000, "IN") == 0


def test_abroad_is_never_free():
    assert shipping_cents(250000, "DE") == 20000
