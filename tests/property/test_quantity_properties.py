from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from immune.domain.quantity import ObservedQuantity, Quantity

positive_integer = st.integers(min_value=1, max_value=999_999_999_999_999)
fraction = st.integers(min_value=0, max_value=999)


pytestmark = pytest.mark.property


@given(positive_integer, fraction)
def test_quantity_roundtrips_three_places(integer: int, frac: int) -> None:
    text = f"{integer}.{frac:03d}"
    quantity = Quantity.parse(text)
    assert str(quantity) == text
    assert Quantity.parse(str(quantity)) == quantity


@given(positive_integer, fraction)
def test_observed_quantity_accepts_non_negative(integer: int, frac: int) -> None:
    text = f"{integer}.{frac:03d}"
    assert str(ObservedQuantity.parse(text)) == text


@given(positive_integer, fraction)
def test_signed_quantity_is_rejected(integer: int, frac: int) -> None:
    try:
        Quantity.parse(f"-{integer}.{frac:03d}")
    except ValueError:
        return
    raise AssertionError("signed quantity was accepted")
