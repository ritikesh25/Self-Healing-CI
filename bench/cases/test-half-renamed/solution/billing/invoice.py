from billing import tax


def invoice_total(lines: list[int], percent: int) -> int:
    return tax.with_tax(sum(lines), percent)
