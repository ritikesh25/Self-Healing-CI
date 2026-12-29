from billing import tax


def refund_total(cents: int, percent: int, fee: int = 0) -> int:
    """Refund the taxed amount minus a fee, never less than zero."""
    return max(tax.add_tax(cents, percent) - fee, 0)
