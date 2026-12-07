"""The event contract as immutable boundary models.

These models are the executable source of truth for syntax. They are strict
(``extra="forbid"``) so unknown fields — including PII, free text and device IDs — are
rejected. Committed JSON Schema files under ``contracts/events/`` are generated from these
models and drift-checked in CI.

Payload fields are flat on the envelope, matching architecture §5.1. Optional fields are
omitted from the canonical form when absent; ``ingested_at`` is added by the gateway and is
never part of the producer contract or the event hash.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, TypeAlias
from uuid import UUID

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    TypeAdapter,
    WithJsonSchema,
    model_validator,
)
from typing_extensions import TypeForm

from immune.domain.ids import (
    GTIN_PATTERN,
    HMAC_REF_PATTERN,
    LOCATION_ID_PATTERN,
    LOT_ID_PATTERN,
    POLICY_VERSION_PATTERN,
    RUN_ID_PATTERN,
    SERIAL_PATTERN,
    SOURCE_ID_PATTERN,
)
from immune.domain.quantity import (
    DECIMAL_CONTEXT,
    OBSERVED_QUANTITY_PATTERN,
    POSITIVE_QUANTITY_PATTERN,
    QUANTITY_PLACES,
    TEMPERATURE_PATTERN,
    TEMPERATURE_PLACES,
)
from immune.domain.time import ensure_utc


class EventClass(StrEnum):
    OBSERVATION = "observation"
    CONTROL = "control"
    CLOCK = "clock"
    DECISION = "decision"


class EventType(StrEnum):
    RECEIPT = "receipt"
    PUTAWAY = "putaway"
    MOVE = "move"
    ALLOCATE = "allocate"
    DEALLOCATE = "deallocate"
    PICK = "pick"
    RETURN = "return"
    COUNT = "count"
    TEMPERATURE = "temperature"
    ADJUSTMENT = "adjustment"
    QUARANTINE = "quarantine"
    RELEASE = "release"
    FREEZE = "freeze"
    UNFREEZE = "unfreeze"
    TICK = "tick"
    SOURCE_HEARTBEAT = "source_heartbeat"
    APPROVAL = "approval"
    REJECTION = "rejection"
    OUTCOME = "outcome"


class Uom(StrEnum):
    EA = "EA"
    CASE = "CASE"
    KG = "KG"
    L = "L"
    M = "M"


class Direction(StrEnum):
    INCREASE = "increase"
    DECREASE = "decrease"


class DeviceClass(StrEnum):
    HANDHELD = "handheld"
    FIXED_SCANNER = "fixed_scanner"
    SENSOR = "sensor"
    MANUAL = "manual"


class ActionLevel(StrEnum):
    L3 = "L3"
    L4 = "L4"


class ActionType(StrEnum):
    ADJUSTMENT = "adjustment"
    QUARANTINE = "quarantine"
    RELEASE = "release"
    FREEZE = "freeze"
    UNFREEZE = "unfreeze"


class RejectionReason(StrEnum):
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    CAPACITY = "capacity"
    SAFETY = "safety"
    EXPIRED = "expired"
    DUPLICATE = "duplicate"
    POLICY = "policy"


class OutcomeKind(StrEnum):
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    INCONCLUSIVE = "inconclusive"
    DUPLICATE = "duplicate"
    SUPERSEDED = "superseded"


class OutcomeReason(StrEnum):
    COUNT_MATCHED = "count_matched"
    COUNT_VARIANCE = "count_variance"
    WRONG_LOCATION = "wrong_location"
    COLD_CHAIN = "cold_chain"
    DATA_GAP = "data_gap"
    RECONCILED = "reconciled"
    POLICY = "policy"


def _decimal_string(value: Any) -> Any:
    """Accept only strings or Decimal instances; JSON numbers are rejected."""
    if isinstance(value, bool):
        raise ValueError("boolean is not a decimal")
    if isinstance(value, (str, Decimal)):
        return value
    raise ValueError("quantities and temperatures must be decimal strings")


def _parse_decimal(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return Decimal(value)
        except ArithmeticError as exc:
            raise ValueError(f"invalid decimal string: {value!r}") from exc
    return value


def _quantize(places: Decimal, value: Decimal) -> Decimal:
    return value.quantize(places, context=DECIMAL_CONTEXT)


def _positive_quantity(value: Decimal) -> Decimal:
    return _quantize(QUANTITY_PLACES, value)


def _observed_quantity(value: Decimal) -> Decimal:
    return _quantize(QUANTITY_PLACES, value)


def _temperature(value: Decimal) -> Decimal:
    return _quantize(TEMPERATURE_PLACES, value)


def _utc(value: Any) -> Any:
    return ensure_utc(value)


RunIdField = Annotated[str, Field(pattern=RUN_ID_PATTERN)]
SourceIdField = Annotated[str, Field(pattern=SOURCE_ID_PATTERN)]
GtinField = Annotated[str, Field(pattern=GTIN_PATTERN)]
LotIdField = Annotated[str, Field(pattern=LOT_ID_PATTERN)]
SerialField = Annotated[str, Field(pattern=SERIAL_PATTERN)]
LocationField = Annotated[str, Field(pattern=LOCATION_ID_PATTERN)]
HmacRefField = Annotated[str, Field(pattern=HMAC_REF_PATTERN)]
PolicyVersionField = Annotated[str, Field(pattern=POLICY_VERSION_PATTERN)]

UtcDatetimeField = Annotated[
    AwareDatetime,
    AfterValidator(_utc),
    WithJsonSchema(
        {
            "type": "string",
            "format": "date-time",
            "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$",
        }
    ),
]
QuantityField = Annotated[
    Decimal,
    BeforeValidator(_decimal_string),
    BeforeValidator(_parse_decimal),
    Field(gt=0, max_digits=18, decimal_places=3),
    AfterValidator(_positive_quantity),
    WithJsonSchema({"type": "string", "pattern": POSITIVE_QUANTITY_PATTERN}),
]
ObservedQuantityField = Annotated[
    Decimal,
    BeforeValidator(_decimal_string),
    BeforeValidator(_parse_decimal),
    Field(ge=0, max_digits=18, decimal_places=3),
    AfterValidator(_observed_quantity),
    WithJsonSchema({"type": "string", "pattern": OBSERVED_QUANTITY_PATTERN}),
]
TemperatureField = Annotated[
    Decimal,
    BeforeValidator(_decimal_string),
    BeforeValidator(_parse_decimal),
    Field(ge=-100, le=100, decimal_places=2),
    AfterValidator(_temperature),
    WithJsonSchema({"type": "string", "pattern": TEMPERATURE_PATTERN}),
]


class _EnvelopeFields(BaseModel):
    """The common envelope. Subclasses add the discriminator fields and payload."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    run_id: RunIdField
    type: EventType
    event_class: EventClass
    occurred_at: UtcDatetimeField
    source_id: SourceIdField
    source_seq: int = Field(ge=0)
    schema_version: Literal[1]
    supersedes_event_id: UUID | None
    device_class: DeviceClass | None = None
    task_id: HmacRefField | None = None
    order_id: HmacRefField | None = None
    line_id: HmacRefField | None = None
    source_ref: HmacRefField | None = None
    serial: SerialField | None = None

    @model_validator(mode="after")
    def _reject_self_supersession(self) -> _EnvelopeFields:
        if self.supersedes_event_id is not None and self.supersedes_event_id == self.event_id:
            raise ValueError("an event cannot supersede itself")
        return self


class ObservationEvent(_EnvelopeFields):
    event_class: Literal[EventClass.OBSERVATION]


class ControlEvent(_EnvelopeFields):
    event_class: Literal[EventClass.CONTROL]
    approval_id: UUID


class ClockEvent(_EnvelopeFields):
    event_class: Literal[EventClass.CLOCK]


class DecisionEvent(_EnvelopeFields):
    event_class: Literal[EventClass.DECISION]


class ReceiptEvent(ObservationEvent):
    type: Literal[EventType.RECEIPT]
    gtin: GtinField
    lot_id: LotIdField
    to_location: LocationField
    qty: QuantityField
    uom: Uom
    expiry: date | None = None


class PutawayEvent(ObservationEvent):
    type: Literal[EventType.PUTAWAY]
    gtin: GtinField
    lot_id: LotIdField
    from_location: LocationField
    to_location: LocationField
    qty: QuantityField
    uom: Uom


class MoveEvent(ObservationEvent):
    type: Literal[EventType.MOVE]
    gtin: GtinField
    lot_id: LotIdField
    from_location: LocationField
    to_location: LocationField
    qty: QuantityField
    uom: Uom


class AllocateEvent(ObservationEvent):
    type: Literal[EventType.ALLOCATE]
    gtin: GtinField
    lot_id: LotIdField
    location: LocationField
    order_id: HmacRefField
    line_id: HmacRefField
    qty: QuantityField
    uom: Uom


class DeallocateEvent(ObservationEvent):
    type: Literal[EventType.DEALLOCATE]
    gtin: GtinField
    lot_id: LotIdField
    location: LocationField
    order_id: HmacRefField
    line_id: HmacRefField
    qty: QuantityField
    uom: Uom


class PickEvent(ObservationEvent):
    type: Literal[EventType.PICK]
    gtin: GtinField
    lot_id: LotIdField
    from_location: LocationField
    qty: QuantityField
    uom: Uom


class ReturnEvent(ObservationEvent):
    type: Literal[EventType.RETURN]
    gtin: GtinField
    lot_id: LotIdField
    to_location: LocationField
    qty: QuantityField
    uom: Uom


class CountEvent(ObservationEvent):
    type: Literal[EventType.COUNT]
    gtin: GtinField
    lot_id: LotIdField
    location: LocationField
    observed_qty: ObservedQuantityField
    uom: Uom


class TemperatureEvent(ObservationEvent):
    type: Literal[EventType.TEMPERATURE]
    lot_id: LotIdField
    location: LocationField
    temp_c: TemperatureField
    gtin: GtinField | None = None


class AdjustmentEvent(ControlEvent):
    type: Literal[EventType.ADJUSTMENT]
    gtin: GtinField
    lot_id: LotIdField
    location: LocationField
    qty: QuantityField
    uom: Uom
    direction: Direction


class QuarantineEvent(ControlEvent):
    type: Literal[EventType.QUARANTINE]
    lot_id: LotIdField
    location: LocationField
    gtin: GtinField | None = None


class ReleaseEvent(ControlEvent):
    type: Literal[EventType.RELEASE]
    lot_id: LotIdField
    location: LocationField
    gtin: GtinField | None = None


class FreezeEvent(ControlEvent):
    type: Literal[EventType.FREEZE]
    location: LocationField


class UnfreezeEvent(ControlEvent):
    type: Literal[EventType.UNFREEZE]
    location: LocationField


class TickEvent(ClockEvent):
    type: Literal[EventType.TICK]

    @model_validator(mode="after")
    def _clock_source(self) -> TickEvent:
        if self.source_id != "clock":
            raise ValueError("tick source_id must be 'clock'")
        return self


class SourceHeartbeatEvent(ClockEvent):
    type: Literal[EventType.SOURCE_HEARTBEAT]


class ApprovalEvent(DecisionEvent):
    type: Literal[EventType.APPROVAL]
    case_id: UUID
    approval_id: UUID
    action_level: ActionLevel
    action_type: ActionType
    policy_version: PolicyVersionField


class RejectionEvent(DecisionEvent):
    type: Literal[EventType.REJECTION]
    case_id: UUID
    approval_id: UUID | None = None
    reason_code: RejectionReason


class OutcomeEvent(DecisionEvent):
    type: Literal[EventType.OUTCOME]
    case_id: UUID
    outcome: OutcomeKind
    reason_code: OutcomeReason | None = None


EVENT_MODELS: dict[EventType, type[_EnvelopeFields]] = {
    EventType.RECEIPT: ReceiptEvent,
    EventType.PUTAWAY: PutawayEvent,
    EventType.MOVE: MoveEvent,
    EventType.ALLOCATE: AllocateEvent,
    EventType.DEALLOCATE: DeallocateEvent,
    EventType.PICK: PickEvent,
    EventType.RETURN: ReturnEvent,
    EventType.COUNT: CountEvent,
    EventType.TEMPERATURE: TemperatureEvent,
    EventType.ADJUSTMENT: AdjustmentEvent,
    EventType.QUARANTINE: QuarantineEvent,
    EventType.RELEASE: ReleaseEvent,
    EventType.FREEZE: FreezeEvent,
    EventType.UNFREEZE: UnfreezeEvent,
    EventType.TICK: TickEvent,
    EventType.SOURCE_HEARTBEAT: SourceHeartbeatEvent,
    EventType.APPROVAL: ApprovalEvent,
    EventType.REJECTION: RejectionEvent,
    EventType.OUTCOME: OutcomeEvent,
}

EventPayload: TypeAlias = (  # noqa: UP040 - TypeAdapter and mypy need a TypeAlias
    ReceiptEvent
    | PutawayEvent
    | MoveEvent
    | AllocateEvent
    | DeallocateEvent
    | PickEvent
    | ReturnEvent
    | CountEvent
    | TemperatureEvent
    | AdjustmentEvent
    | QuarantineEvent
    | ReleaseEvent
    | FreezeEvent
    | UnfreezeEvent
    | TickEvent
    | SourceHeartbeatEvent
    | ApprovalEvent
    | RejectionEvent
    | OutcomeEvent
)

EventDiscriminated: TypeAlias = Annotated[  # noqa: UP040 - TypeAdapter and mypy need a TypeAlias
    EventPayload, Field(discriminator="type")
]

EventAdapter: TypeAdapter[EventPayload] = TypeAdapter(
    TypeForm(EventDiscriminated),  # type: ignore[arg-type]
)


class Envelope(BaseModel):
    """Envelope-only schema used for documentation and boundary tests."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    run_id: RunIdField
    type: EventType
    event_class: EventClass
    occurred_at: UtcDatetimeField
    source_id: SourceIdField
    source_seq: int = Field(ge=0)
    schema_version: Literal[1]
    supersedes_event_id: UUID | None
    device_class: DeviceClass | None = None
    task_id: HmacRefField | None = None
    order_id: HmacRefField | None = None
    line_id: HmacRefField | None = None
    source_ref: HmacRefField | None = None
    serial: SerialField | None = None


def parse_event(raw: Any) -> EventPayload:
    """Validate a JSON-compatible mapping and return the concrete event model."""
    return EventAdapter.validate_python(raw)


def validate_event_json(raw: bytes | str) -> EventPayload:
    """Validate raw JSON bytes without permitting trailing garbage."""
    return EventAdapter.validate_json(raw)


def event_type_of(event: _EnvelopeFields) -> EventType:
    return EventType(str(event.type))


def event_class_of(event: _EnvelopeFields) -> EventClass:
    return EventClass(str(event.event_class))


def is_control_event(event: _EnvelopeFields) -> bool:
    return event.event_class == EventClass.CONTROL


def event_summary(event: _EnvelopeFields) -> dict[str, Any]:
    """Safe loggable summary; never includes payload or free text."""
    return {
        "event_id": str(event.event_id),
        "run_id": event.run_id,
        "type": str(event.type),
        "event_class": str(event.event_class),
        "source_id": event.source_id,
        "source_seq": event.source_seq,
        "schema_version": event.schema_version,
    }
