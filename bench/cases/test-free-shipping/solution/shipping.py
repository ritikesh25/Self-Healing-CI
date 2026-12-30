def shipping_cents(order_cents: int, country: str) -> int:
    """Return the shipping price.

    Domestic ("IN") orders cost 5000 and all others 20000. Domestic orders of 100000 or more ship
    free. Orders to other countries never ship free.
    """
    if country != "IN":
        return 20000
    return 0 if order_cents >= 100000 else 5000
