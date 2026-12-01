from __future__ import annotations

from decimal import Decimal

import pytest

from immune.domain.quantity import (
    MAX_QUANTITY,
    ObservedQuantity,
    Quantity,
    Temperature,
    format_fixed,
)

pytestmark = pytest.mark.unit


def test_quantity_parses_and_normalizes() -> None:
    assert str(Quantity.parse("12.000")) == "12.000"
    assert str(Quantity.parse("12.00")) == "12.000"
    assert str(Quantity.from_decimal(Decimal("1.2345"))) == "1.235"
    assert str(Quantity.from_decimal(3)) == "3.000"


def test_quantity_rejects_zero_negative_and_overflow() -> None:
    with pytest.raises(ValueError):
        Quantity.parse("0.000")
    with pytest.raises(ValueError):
        Quantity.parse("-1.000")
    with pytest.raises(ValueError):
        Quantity.parse("1000000000000000.000")
    with pytest.raises(ValueError):
        Quantity.parse("not-a-number")
    with pytest.raises(ValueError):
        Quantity.from_decimal(MAX_QUANTITY + Decimal("0.001"))


def test_quantity_rejects_floats_and_booleans() -> None:
    with pytest.raises(ValueError):
        Quantity.from_decimal(1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Quantity.from_decimal(True)  # type: ignore[arg-type]


def test_observed_quantity_allows_zero() -> None:
    assert str(ObservedQuantity.parse("0.000")) == "0.000"
    assert str(ObservedQuantity.parse("4.5")) == "4.500"
    with pytest.raises(ValueError):
        ObservedQuantity.parse("-0.001")


def test_temperature_range_and_scale() -> None:
    assert str(Temperature.parse("-18.5")) == "-18.50"
    assert str(Temperature.parse("4")) == "4.00"
    with pytest.raises(ValueError):
        Temperature.parse("120.00")
    with pytest.raises(ValueError):
        Temperature.parse("-100.01")


def test_rounding_is_half_up_and_fixed() -> None:
    assert format_fixed(Decimal("2.3455"), Decimal("0.001")) == "2.346"
    assert format_fixed(Decimal("2.3444"), Decimal("0.001")) == "2.344"
