"""Quantity and temperature primitives.

Contract rules (architecture §5.1, §5.2):

* Inventory quantities are positive ``Decimal(18,3)`` values with no sign. Direction is
  carried by the event type (or ``adjustment.direction``), never by the number.
* Counts carry an absolute ``observed_qty``; zero is a legitimate observation of an empty
  location, so that one field accepts non-negative values. No field accepts a negative
  quantity.
* Inputs are decimal *strings*. Floats never enter a hashed record.
* The Decimal context and rounding mode are fixed here and documented in ADR-0004 and
  ``docs/event-contract.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation
from typing import ClassVar

#: Fixed Decimal context. Precision is wider than the stored scale so intermediate
#: quantization cannot silently lose integer digits before the range checks run.
DECIMAL_CONTEXT = Context(prec=28, rounding=ROUND_HALF_UP)

#: ``Decimal(18,3)``: 15 integer digits and exactly three fractional digits.
MAX_QUANTITY = Decimal("999999999999999.999")
QUANTITY_PLACES = Decimal("0.001")

#: Negative temperatures are real; the contract permits ``-100.00`` .. ``99.99``.
TEMPERATURE_PLACES = Decimal("0.01")
MIN_TEMPERATURE = Decimal("-100.00")
MAX_TEMPERATURE = Decimal("99.99")

POSITIVE_QUANTITY_PATTERN = r"^(?:[1-9][0-9]{0,14})\.[0-9]{3}$"
OBSERVED_QUANTITY_PATTERN = r"^(?:0|[1-9][0-9]{0,14})\.[0-9]{3}$"
TEMPERATURE_PATTERN = r"^-?(?:[0-9]|[1-9][0-9])\.[0-9]{2}$"


def format_fixed(value: Decimal, places: Decimal) -> str:
    """Return a fixed-scale decimal string with no sign prefix and no exponent."""
    quantized = value.quantize(places, context=DECIMAL_CONTEXT)
    return f"{quantized:f}"


def _coerce_decimal(raw: str | int | Decimal) -> Decimal:
    if isinstance(raw, bool):
        raise ValueError("boolean is not a quantity")
    if isinstance(raw, float):
        raise ValueError("floats are not accepted; use a decimal string")
    try:
        return DECIMAL_CONTEXT.create_decimal(raw)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"invalid decimal quantity: {raw!r}") from exc


@dataclass(frozen=True, slots=True)
class Quantity:
    """A positive, three-decimal inventory quantity."""

    value: Decimal
    _allow_zero: ClassVar[bool] = False

    def __post_init__(self) -> None:
        value = _coerce_decimal(self.value)
        if not value.is_finite():
            raise ValueError("quantity must be finite")
        if not self._allow_zero and value <= 0:
            raise ValueError("inventory quantities must be positive")
        if value < 0:
            raise ValueError("inventory quantities cannot be negative")
        if value > MAX_QUANTITY:
            raise ValueError(f"quantity exceeds Decimal(18,3): {value}")
        normalized = value.quantize(QUANTITY_PLACES, context=DECIMAL_CONTEXT)
        object.__setattr__(self, "value", normalized)

    @classmethod
    def parse(cls, raw: str) -> Quantity:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("quantity must be a non-empty decimal string")
        return cls(_coerce_decimal(raw))

    @classmethod
    def from_decimal(cls, raw: Decimal | int | str) -> Quantity:
        return cls(_coerce_decimal(raw))

    def __str__(self) -> str:
        return format_fixed(self.value, QUANTITY_PLACES)

    def __add__(self, other: Quantity) -> Quantity:
        return type(self).from_decimal(self.value + other.value)

    def __sub__(self, other: Quantity) -> Quantity:
        return Quantity.from_decimal(self.value - other.value)


class ObservedQuantity(Quantity):
    """An absolute count observation; zero is valid, negatives are not."""

    _allow_zero: ClassVar[bool] = True


@dataclass(frozen=True, slots=True)
class Temperature:
    """A Celsius temperature with two decimal places and a physical range."""

    value: Decimal

    def __post_init__(self) -> None:
        value = _coerce_decimal(self.value)
        if not value.is_finite():
            raise ValueError("temperature must be finite")
        if value < MIN_TEMPERATURE or value > MAX_TEMPERATURE:
            raise ValueError(f"temperature outside [{MIN_TEMPERATURE}, {MAX_TEMPERATURE}]")
        object.__setattr__(
            self,
            "value",
            value.quantize(TEMPERATURE_PLACES, context=DECIMAL_CONTEXT),
        )

    @classmethod
    def parse(cls, raw: str) -> Temperature:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("temperature must be a non-empty decimal string")
        return cls(_coerce_decimal(raw))

    def __str__(self) -> str:
        return format_fixed(self.value, TEMPERATURE_PLACES)
