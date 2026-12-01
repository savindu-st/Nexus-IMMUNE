from __future__ import annotations

import pytest

from immune.application.schema_versions import (
    CURRENT_EVENT_SCHEMA_VERSION,
    SchemaVersionPolicy,
    current_policy,
)
from immune.domain.errors import UnsupportedSchemaVersion
from immune.domain.events import EventType

pytestmark = pytest.mark.unit


def test_current_policy_accepts_v1_and_rejects_unknown() -> None:
    policy = current_policy(EventType.RECEIPT)
    assert policy.current == CURRENT_EVENT_SCHEMA_VERSION == 1
    policy.check(1)
    with pytest.raises(UnsupportedSchemaVersion):
        policy.check(2)
    with pytest.raises(UnsupportedSchemaVersion):
        policy.check(0)


def test_n1_harness_accepts_previous_version() -> None:
    policy = SchemaVersionPolicy(event_type=EventType.RECEIPT, current=2, previous=(1,))
    assert policy.supports(1)
    assert policy.supports(2)
    assert not policy.supports(3)
    policy.check(1)
    with pytest.raises(UnsupportedSchemaVersion):
        policy.check(3)


def test_invalid_policy_windows() -> None:
    with pytest.raises(ValueError):
        SchemaVersionPolicy(event_type=EventType.RECEIPT, current=0)
    with pytest.raises(ValueError):
        SchemaVersionPolicy(event_type=EventType.RECEIPT, current=2, previous=(2,))
    with pytest.raises(ValueError):
        SchemaVersionPolicy(event_type=EventType.RECEIPT, current=3, previous=(1, 1))
