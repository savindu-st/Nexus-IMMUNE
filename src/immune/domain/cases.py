"""Case, evidence and shadow-control records for the Phase 1 vertical slice.

Evidence cards and shadow-action records are immutable, append-only values. Their canonical
form is what the action log hashes; wall-clock ``created_at`` is excluded by
``application.canonical.ACTION_LOG_EXCLUDED_FIELDS``. Reason codes are enumerated: no free
text is stored anywhere on a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from immune.domain.aggregates import CaseKey
from immune.domain.time import format_utc

QUANTITY = Decimal("0.001")


class CaseStatus(StrEnum):
    OPEN = "OPEN"
    TRIAGED = "TRIAGED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    ACTIONED = "ACTIONED"
    CLOSED_CONFIRMED = "CLOSED_CONFIRMED"
    CLOSED_REJECTED = "CLOSED_REJECTED"
    SUPERSEDED = "SUPERSEDED"
    EXPIRED = "EXPIRED"


OPEN_CASE_STATUSES: frozenset[str] = frozenset(
    {
        CaseStatus.OPEN,
        CaseStatus.TRIAGED,
        CaseStatus.AWAITING_APPROVAL,
        CaseStatus.ACTIONED,
    }
)


class ArchetypeFamily(StrEnum):
    """Initial compatible archetype family (architecture §7.1)."""

    PHANTOM_RECEIPT = "phantom_receipt"
    MISSING_SCAN = "missing_scan"
    WRONG_LOCATION = "wrong_location"
    SKU_SUBSTITUTION = "sku_substitution"
    COLD_CHAIN = "cold_chain"
    DUPLICATE_SERIAL = "duplicate_serial"
    NEGATIVE_AVAILABLE = "negative_available"
    DATA_GAP = "data_gap"


class EvidenceReason(StrEnum):
    """Enumerated reason codes accepted by the Query contract."""

    MISSING_SCAN = "missing_scan"
    PHANTOM_RECEIPT = "phantom_receipt"
    WRONG_LOCATION = "wrong_location"
    SKU_SUBSTITUTION = "sku_substitution"
    COLD_CHAIN = "cold_chain"
    DUPLICATE_SERIAL = "duplicate_serial"
    NEGATIVE_AVAILABLE = "negative_available"
    DATA_GAP = "data_gap"


def case_key(run_id: str, gtin: str, location_key: str, family: ArchetypeFamily) -> str:
    return CaseKey(run_id, gtin, location_key, family.value).as_string()


@dataclass(frozen=True, slots=True)
class EvidenceCard:
    """Immutable evidence for one case version (architecture §5.6)."""

    evidence_id: UUID
    case_id: UUID
    run_id: str
    version: int
    reason_code: EvidenceReason
    state_revision: int
    aggregate_version: int
    state_hash: str
    event_ids: tuple[UUID, ...]
    obligation_id: UUID
    gtin: str
    location_id: str
    lot_id: str
    qty: Decimal
    deadline: datetime
    observed_at: datetime
    provisional: bool
    policy_version: str
    created_at: datetime
    state_basis: str = "provisional"
    state_hash_version: str = "twin.v1"
    feature_window_ids: tuple[UUID, ...] = ()
    canonical_state_revision: int | None = None
    finalized_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError("evidence version must be >= 1")
        if len(self.state_hash) != 64 or any(
            character not in "0123456789abcdef" for character in self.state_hash
        ):
            raise ValueError("state_hash must be 64 lowercase hex characters")
        if not self.event_ids:
            raise ValueError("an evidence card must reference at least one event")
        if self.qty < Decimal("0"):
            raise ValueError("evidence quantity must be non-negative")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "evidence",
            "evidence_id": str(self.evidence_id),
            "case_id": str(self.case_id),
            "run_id": self.run_id,
            "version": self.version,
            "reason_code": self.reason_code.value,
            "state_revision": self.state_revision,
            "aggregate_version": self.aggregate_version,
            "state_hash": self.state_hash,
            "event_ids": [str(event_id) for event_id in self.event_ids],
            "obligation_id": str(self.obligation_id),
            "gtin": self.gtin,
            "location_id": self.location_id,
            "lot_id": self.lot_id,
            "qty": f"{self.qty.quantize(QUANTITY):.3f}",
            "deadline": format_utc(self.deadline),
            "observed_at": format_utc(self.observed_at),
            "provisional": self.provisional,
            "policy_version": self.policy_version,
            "created_at": format_utc(self.created_at),
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> EvidenceCard:
        from immune.domain.time import ensure_utc

        def parse(value: str) -> datetime:
            return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))

        finalized = raw.get("finalized_at")
        return cls(
            evidence_id=UUID(str(raw["evidence_id"])),
            case_id=UUID(str(raw["case_id"])),
            run_id=str(raw["run_id"]),
            version=int(raw["version"]),
            reason_code=EvidenceReason(str(raw["reason_code"])),
            state_revision=int(raw["state_revision"]),
            aggregate_version=int(raw["aggregate_version"]),
            state_hash=str(raw["state_hash"]),
            event_ids=tuple(UUID(str(value)) for value in raw["event_ids"]),
            obligation_id=UUID(str(raw["obligation_id"])),
            gtin=str(raw["gtin"]),
            location_id=str(raw["location_id"]),
            lot_id=str(raw["lot_id"]),
            qty=Decimal(str(raw["qty"])),
            deadline=parse(str(raw["deadline"])),
            observed_at=parse(str(raw["observed_at"])),
            provisional=bool(raw["provisional"]),
            policy_version=str(raw["policy_version"]),
            created_at=parse(str(raw["created_at"])),
            state_basis=str(raw.get("state_basis", "provisional")),
            state_hash_version=str(raw.get("state_hash_version", "twin.v1")),
            feature_window_ids=tuple(
                UUID(str(value)) for value in raw.get("feature_window_ids", [])
            ),
            canonical_state_revision=(
                int(raw["canonical_state_revision"])
                if raw.get("canonical_state_revision") is not None
                else None
            ),
            finalized_at=parse(str(finalized)) if finalized else None,
        )

    def canonical_dict_v2(self) -> dict[str, Any]:
        """Finalized-scope canonical form (``twin.v2`` / action-log scope ``finalized``)."""
        body = self.canonical_dict()
        body.update(
            {
                "state_basis": self.state_basis,
                "state_hash_version": self.state_hash_version,
                "feature_window_ids": [str(value) for value in self.feature_window_ids],
                "canonical_state_revision": self.canonical_state_revision,
                "finalized_at": format_utc(self.finalized_at) if self.finalized_at else None,
            }
        )
        return body


@dataclass(frozen=True, slots=True)
class ShadowAction:
    """What the control writer would have done (architecture §7.5, shadow mode).

    Phase 1 never reserves or consumes an approval and never calls a WMS: the fields say so
    explicitly so an audit reader cannot mistake this record for an executed action.
    """

    shadow_action_id: UUID
    run_id: str
    case_id: UUID
    action: str
    target_location_id: str
    reason_code: EvidenceReason
    policy_version: str
    created_at: datetime

    def __post_init__(self) -> None:
        if self.action not in {"L1_observe", "L2_count", "L3_quarantine", "L4_freeze"}:
            raise ValueError(f"unsupported shadow action: {self.action}")

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "record_type": "shadow_action",
            "shadow_action_id": str(self.shadow_action_id),
            "run_id": self.run_id,
            "case_id": str(self.case_id),
            "action": self.action,
            "target_location_id": self.target_location_id,
            "reason_code": self.reason_code.value,
            "policy_version": self.policy_version,
            "execution_mode": "shadow",
            "approval_reserved": False,
            "approval_consumed": False,
            "wms_called": False,
            "created_at": format_utc(self.created_at),
        }

    @classmethod
    def from_canonical_dict(cls, raw: dict[str, Any]) -> ShadowAction:
        from immune.domain.time import ensure_utc

        return cls(
            shadow_action_id=UUID(str(raw["shadow_action_id"])),
            run_id=str(raw["run_id"]),
            case_id=UUID(str(raw["case_id"])),
            action=str(raw["action"]),
            target_location_id=str(raw["target_location_id"]),
            reason_code=EvidenceReason(str(raw["reason_code"])),
            policy_version=str(raw["policy_version"]),
            created_at=ensure_utc(
                datetime.fromisoformat(str(raw["created_at"]).replace("Z", "+00:00"))
            ),
        )
