from decimal import ROUND_HALF_UP, Decimal


def to_cents(amount: str) -> int:
    """Convert an amount such as "1.25" to cents, rounding half up as the contract requires."""
    return int((Decimal(amount) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
