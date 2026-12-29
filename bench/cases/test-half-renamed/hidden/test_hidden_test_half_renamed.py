from billing.invoice import invoice_total
from billing.refund import refund_total


def test_the_untested_caller_was_fixed_too():
    assert refund_total(1000, 20, fee=100) == 1100
    assert refund_total(10, 0, fee=100) == 0


def test_invoice():
    assert invoice_total([333], 10) == 366
