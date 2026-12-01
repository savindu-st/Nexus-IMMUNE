"""Aggregate keys and the expected-version command shape (architecture §3.7).

Every aggregate has exactly one writer and a monotonically increasing
``aggregate_version``. Commands that mutate an aggregate carry the expected version; a
mismatch is an explicit conflict, never a silent overwrite.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TypeVar

from immune.domain.ids import validate_run_id


class AggregateType(StrEnum):
    STOCK_BALANCE = "stock_balance"
    STOCK_SERIAL = "stock_serial"
    ALLOCATION = "allocation"
    CASE = "case"
    OBLIGATION = "obligation"


@dataclass(frozen=True, slots=True)
class StockBalanceKey:
    run_id: str
    gtin: str
    location_id: str
    lot_id: str
    status: str

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if not self.gtin or not self.location_id or not self.lot_id or not self.status:
            raise ValueError("stock balance key fields must be non-empty")

    @property
    def aggregate_type(self) -> AggregateType:
        return AggregateType.STOCK_BALANCE


@dataclass(frozen=True, slots=True)
class StockSerialKey:
    run_id: str
    serial: str

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if not self.serial:
            raise ValueError("serial must be non-empty")

    @property
    def aggregate_type(self) -> AggregateType:
        return AggregateType.STOCK_SERIAL


@dataclass(frozen=True, slots=True)
class AllocationKey:
    run_id: str
    order_id: str
    line_id: str

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if not self.order_id or not self.line_id:
            raise ValueError("order_id and line_id must be non-empty")

    @property
    def aggregate_type(self) -> AggregateType:
        return AggregateType.ALLOCATION


@dataclass(frozen=True, slots=True)
class CaseKey:
    """Stable case identity (architecture §7.1)."""

    run_id: str
    gtin: str
    location_key: str
    archetype_family: str

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        for name in ("gtin", "location_key", "archetype_family"):
            if not getattr(self, name):
                raise ValueError(f"case key field {name} must be non-empty")

    @property
    def aggregate_type(self) -> AggregateType:
        return AggregateType.CASE

    def as_string(self) -> str:
        return "|".join((self.run_id, self.gtin, self.location_key, self.archetype_family))


@dataclass(frozen=True, slots=True)
class ObligationKey:
    run_id: str
    obligation_id: str

    def __post_init__(self) -> None:
        validate_run_id(self.run_id)
        if not self.obligation_id:
            raise ValueError("obligation_id must be non-empty")

    @property
    def aggregate_type(self) -> AggregateType:
        return AggregateType.OBLIGATION


AggregateKey = StockBalanceKey | StockSerialKey | AllocationKey | CaseKey | ObligationKey

StateT = TypeVar("StateT")


@dataclass(frozen=True, slots=True)
class VersionedCommand[StateT]:
    """A command that must be applied at exactly ``expected_version``."""

    aggregate_key: AggregateKey
    expected_version: int
    payload: StateT

    def __post_init__(self) -> None:
        if self.expected_version < 0:
            raise ValueError("expected_version must be non-negative")
