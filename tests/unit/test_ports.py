from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from immune.adapters.artifacts import LocalArtifactStore
from immune.adapters.clock.system import FixedClock, ReplayClock, SimulatorClock, SystemClock
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import (
    InMemoryArtifactStore,
    InMemoryCaseRepository,
    InMemoryStateRepository,
)
from immune.adapters.simulator.stub import SimulatorStub
from immune.adapters.wms.stub import StubWmsWriter
from immune.application.ports import (
    ArtifactStore,
    CaseRecord,
    CaseRepository,
    Clock,
    CommandState,
    EventSink,
    EventSource,
    StateRepository,
    StoredState,
    WmsCommand,
    WmsWriter,
)
from immune.domain.errors import AggregateVersionConflict, ArtifactNotFound, CaseNotFound
from immune.domain.events import ActionType

pytestmark = pytest.mark.unit


def test_in_memory_event_log_implements_ports(fixed_clock: FixedClock) -> None:
    log = InMemoryEventLog(fixed_clock)
    assert isinstance(log, EventSink)
    assert isinstance(log, EventSource)
    assert isinstance(fixed_clock, Clock)


def test_state_repository_optimistic_concurrency() -> None:
    repository = InMemoryStateRepository()
    assert isinstance(repository, StateRepository)
    state = StoredState(
        aggregate_type="stock_balance",
        aggregate_key="run|gtin|loc|lot|available",
        version=0,
        state={"on_hand": "1.000"},
        last_event_offset=1,
    )
    saved = repository.save(state, expected_version=0)
    assert saved.version == 1
    with pytest.raises(AggregateVersionConflict):
        repository.save(state, expected_version=0)


def test_case_repository_lifecycle() -> None:
    repository = InMemoryCaseRepository()
    assert isinstance(repository, CaseRepository)
    case = CaseRecord(
        case_id=uuid4(),
        run_id="run-1",
        case_key="run-1|gtin|loc|family",
        status="OPEN",
        version=0,
    )
    created = repository.create(case)
    assert created.version == 0
    updated = repository.update(
        CaseRecord(
            case_id=case.case_id,
            run_id=case.run_id,
            case_key=case.case_key,
            status="TRIAGED",
            version=0,
        ),
        expected_version=0,
    )
    assert updated.version == 1
    assert repository.list_open("run-1")[0].status == "TRIAGED"
    with pytest.raises(AggregateVersionConflict):
        repository.update(case, expected_version=0)
    with pytest.raises(CaseNotFound):
        repository.update(CaseRecord(uuid4(), "run-1", "k", "OPEN", 0), expected_version=0)


def test_artifact_store_is_content_addressed(tmp_path: object) -> None:
    for store in (InMemoryArtifactStore(), LocalArtifactStore(tmp_path)):  # type: ignore[arg-type]
        assert isinstance(store, ArtifactStore)
        ref = store.put(b"canonical bytes", media_type="application/json")
        assert store.exists(ref.digest)
        assert store.get(ref.digest) == b"canonical bytes"
        assert ref.size == len(b"canonical bytes")
        with pytest.raises(ArtifactNotFound):
            store.get("sha256:" + "0" * 64)


def test_wms_stub_honours_idempotency() -> None:
    writer = StubWmsWriter()
    assert isinstance(writer, WmsWriter)
    command = WmsCommand(
        command_id=uuid4(),
        run_id="run-1",
        approval_id=uuid4(),
        action_type=ActionType.QUARANTINE,
        idempotency_key="idem-1",
        target_hash=b"a" * 32,
        parameters_hash=b"b" * 32,
        payload={"action": "quarantine"},
    )
    first = writer.write(command)
    second = writer.write(command)
    assert first == second
    assert first.state is CommandState.APPLIED
    assert writer.calls == 1
    assert writer.get(command.command_id) == first


def test_clock_adapters_are_deterministic_and_monotonic() -> None:
    fixed = FixedClock(datetime(2026, 1, 5, 8, 0, tzinfo=UTC))
    assert fixed.now() == datetime(2026, 1, 5, 8, 0, tzinfo=UTC)
    fixed.advance(timedelta(minutes=1))
    assert fixed.now().minute == 1
    with pytest.raises(ValueError):
        fixed.advance(timedelta(minutes=-1))
    replay = ReplayClock(datetime(2026, 1, 1, tzinfo=UTC))
    replay.observe(datetime(2026, 1, 2, tzinfo=UTC))
    assert replay.now() == datetime(2026, 1, 2, tzinfo=UTC)
    simulator = SimulatorClock(datetime(2026, 1, 5, 8, 0, tzinfo=UTC))
    simulator.advance_to(datetime(2026, 1, 5, 9, 0, tzinfo=UTC))
    simulator.advance_to(datetime(2026, 1, 5, 8, 30, tzinfo=UTC))
    assert simulator.now() == datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
    assert isinstance(SystemClock(), Clock)


def test_simulator_stub_emits_nothing() -> None:
    stub = SimulatorStub("run-1")
    assert stub.emit() == []
    assert stub.status()["emits"] == 0
