from billing.invoice import invoice_total
from billing.tax import with_tax


def test_with_tax():
    assert with_tax(1000, 20) == 1200


def test_invoice():
    assert invoice_total([500, 500], 20) == 1200
