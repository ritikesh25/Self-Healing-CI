from billing import tax


def invoice_total(lines: list[int], percent: int) -> int:
    return tax.add_tax(sum(lines), percent)
