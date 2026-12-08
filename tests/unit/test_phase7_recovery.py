from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from immune.adapters.clock.system import FixedClock
from immune.adapters.db.archive import ArchiveRecord, read_archive, write_archive
from immune.adapters.in_memory.recovery import (
    InMemoryRecoveryRepository,
    seed_test_dead_letter,
)
from immune.application.recovery import RecoveryService
from immune.domain.recovery import ResolutionCode

pytestmark = [pytest.mark.unit, pytest.mark.phase7]


def test_dead_letter_replay_resolves_and_records_attempts() -> None:
    repository = InMemoryRecoveryRepository()
    seed_test_dead_letter(repository, run_id="run-1")
    service = RecoveryService(repository, FixedClock(datetime(2026, 3, 1, 12, tzinfo=UTC)))
    record, drill = service.replay_dead_letter("run-1", 1, lambda _row: ResolutionCode.REPLAYED)
    assert record.resolution_code is ResolutionCode.REPLAYED
    assert record.resolved_at is not None
    assert record.replay_attempts == 1
    assert drill.status.value == "pass"
    assert service.list_drills("run-1")[0].drill_type.value == "dlq_replay"


def test_poison_event_stays_open_with_an_attempt_count() -> None:
    repository = InMemoryRecoveryRepository()
    seed_test_dead_letter(repository, run_id="run-1")
    service = RecoveryService(repository, FixedClock())
    record, drill = service.replay_dead_letter("run-1", 1, lambda _row: ResolutionCode.POISON)
    assert record.resolved_at is None
    assert record.resolution_code is ResolutionCode.POISON
    assert record.replay_attempts == 1
    assert drill.status.value == "fail"
    assert [row.dead_letter_id for row in service.list_dead_letters("run-1")] == [1]


def test_replay_exception_is_a_visible_poison_not_a_crash() -> None:
    repository = InMemoryRecoveryRepository()
    seed_test_dead_letter(repository, run_id="run-1")
    service = RecoveryService(repository, FixedClock())

    def explode(_row: object) -> ResolutionCode:
        raise RuntimeError("simulated replay failure")

    record, drill = service.replay_dead_letter("run-1", 1, explode)
    assert record.resolution_code is ResolutionCode.POISON
    assert record.replay_attempts == 1
    assert drill.status.value == "fail"


def test_archive_round_trip_preserves_offsets_and_json(tmp_path: Path) -> None:
    records = (
        ArchiveRecord(
            event_offset=3,
            event_json='{"event":"a"}',
            canonical_hash="a" * 64,
            occurred_at="2026-03-01T00:00:00Z",
            ingested_at="2026-03-01T00:00:01Z",
            late=False,
        ),
        ArchiveRecord(
            event_offset=4,
            event_json='{"event":"b"}',
            canonical_hash="b" * 64,
            occurred_at="2026-03-01T00:00:02Z",
            ingested_at="2026-03-01T00:00:03Z",
            late=True,
        ),
    )
    digest = write_archive(tmp_path / "archive.parquet", records)
    assert digest.startswith("sha256:")
    restored = read_archive(tmp_path / "archive.parquet")
    assert restored == records
    assert write_archive(tmp_path / "second.parquet", records) == digest
