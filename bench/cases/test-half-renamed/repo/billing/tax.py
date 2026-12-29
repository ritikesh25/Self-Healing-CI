def with_tax(cents: int, percent: int) -> int:
    """Add tax to an amount in cents, rounding half up."""
    return cents + (cents * percent + 50) // 100
