from decimal import Decimal

import pytest

from operations.templatetags.formatting import cost, qty, xof

NBSP = "\u00a0"


@pytest.mark.parametrize("valeur,attendu", [
    (0, f"0{NBSP}XOF"), (1200, f"1{NBSP}200{NBSP}XOF"), (1234567, f"1{NBSP}234{NBSP}567{NBSP}XOF"),
    (Decimal("3001.5"), f"3{NBSP}002{NBSP}XOF"),  # demi vers le haut
    (Decimal("999.4999"), f"999{NBSP}XOF"), (-1500, f"-1{NBSP}500{NBSP}XOF"), (None, "—"),
])
def test_xof(valeur, attendu):
    assert xof(valeur) == attendu


@pytest.mark.parametrize("valeur,attendu", [
    (Decimal("10.000"), "10"), (Decimal("2.500"), "2,5"), (Decimal("1234.567"), f"1{NBSP}234,567"),
    (Decimal("0.000"), "0"), (Decimal("100.000"), "100"), (None, "—"),
])
def test_qty(valeur, attendu):
    assert qty(valeur) == attendu


@pytest.mark.parametrize("valeur,attendu", [
    (Decimal("1000.0000"), f"1{NBSP}000{NBSP}XOF"),
    (Decimal("1000.6667"), f"1{NBSP}000,67{NBSP}XOF"),
    (Decimal("333.3333"), f"333,33{NBSP}XOF"), (None, "—"),
])
def test_cost(valeur, attendu):
    assert cost(valeur) == attendu
