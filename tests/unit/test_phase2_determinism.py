from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from immune.application.canonical import state_hash
from immune.domain.twin_v2 import (
    FeatureWindow,
    SourceClass,
    SourceState,
    SourceStatus,
    TwinStateV2,
)

pytestmark = pytest.mark.unit


def test_state_hash_excludes_live_watermarks_sources_and_feature_windows() -> None:
    state = TwinStateV2(run_id="run-hash")
    baseline = state_hash(state.canonical_dict())
    state.sources["wms.receiving"] = SourceState(
        source_id="wms.receiving",
        source_class=SourceClass.SCANNER,
        allowed_lateness=timedelta(0),
        max_idle=timedelta(minutes=30),
        status=SourceStatus.HEALTHY,
        last_seen=datetime(2026, 1, 1, tzinfo=UTC),
    )
    object.__setattr__(state, "live_revision", 42)
    object.__setattr__(state, "global_watermark", datetime(2026, 1, 1, tzinfo=UTC))
    state.feature_windows[uuid4()] = FeatureWindow(
        feature_window_id=uuid4(),
        run_id="run-hash",
        entity_key="01234567890123|DOCK-1",
        window_type="hourly",
        window_start=datetime(2026, 1, 1, tzinfo=UTC),
        window_end=datetime(2026, 1, 2, tzinfo=UTC),
        feature_version=1,
        state_revision=1,
        features={"count.receipt": 1},
        canonical_key="x",
    )
    assert state_hash(state.canonical_dict()) == baseline


def test_state_hash_includes_canonical_revision_and_balance() -> None:
    from immune.domain.twin import StockBalance, StockKey

    state = TwinStateV2(run_id="run-hash")
    key = StockKey("run-hash", "01234567890123", "DOCK-1", "LOT-1")
    state.balances[key] = StockBalance(key=key, on_hand=Decimal("5.000"))
    assert state_hash(state.canonical_dict()) != state_hash(
        TwinStateV2(run_id="run-hash").canonical_dict()
    )
    object.__setattr__(state, "state_revision", 1)
    assert state_hash(state.canonical_dict()) != state_hash(
        replace(state, state_revision=2).canonical_dict()
    )


def test_finalized_action_log_excludes_provisional_cases_by_default() -> None:
    from uuid import uuid4

    from immune.adapters.in_memory.repositories import InMemoryCaseRepository
    from immune.application.action_log import build_finalized_action_log
    from immune.application.ports import CaseRecord

    repository = InMemoryCaseRepository()
    provisional = CaseRecord(
        case_id=uuid4(),
        run_id="run-hash",
        case_key="run-hash|gtin|loc|phantom_receipt",
        status="OPEN",
        version=0,
        provisional_basis=True,
    )
    repository.create(provisional)
    assert build_finalized_action_log(repository, "run-hash") == []

    repository.update(
        replace(
            provisional,
            provisional_basis=False,
            canonical_state_revision=7,
            finalized_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
        expected_version=0,
    )
    records = build_finalized_action_log(repository, "run-hash")
    assert len(records) == 1
    assert records[0]["canonical_state_revision"] == 7
