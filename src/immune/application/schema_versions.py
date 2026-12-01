"""Schema-version policy and the N-1 compatibility harness.

The current contract is v1 for every event type. A type's version is carried in the
envelope. Producers and consumers support the current and previous version (N-1); a
breaking change requires a new major and an upcaster for replay. This module keeps the
policy executable and lets tests exercise the harness with a synthetic v1/v2 pair before a
second version exists.
"""

from __future__ import annotations

from dataclasses import dataclass

from immune.domain.errors import UnsupportedSchemaVersion
from immune.domain.events import EventType

CURRENT_EVENT_SCHEMA_VERSION = 1
SUPPORTED_EVENT_SCHEMA_VERSIONS: tuple[int, ...] = (1,)


@dataclass(frozen=True, slots=True)
class SchemaVersionPolicy:
    """The support window for one event type."""

    event_type: EventType
    current: int
    previous: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.current < 1:
            raise ValueError("current schema version must be >= 1")
        if any(version < 1 or version >= self.current for version in self.previous):
            raise ValueError("previous versions must be positive and below current")
        if len(set(self.previous)) != len(self.previous):
            raise ValueError("previous versions must be unique")

    @property
    def supported(self) -> tuple[int, ...]:
        return (self.current, *self.previous)

    def supports(self, version: int) -> bool:
        return version in self.supported

    def check(self, version: int) -> None:
        if not self.supports(version):
            raise UnsupportedSchemaVersion(
                f"{self.event_type} schema_version {version} is unsupported; "
                f"supported: {self.supported}",
                event_type=str(self.event_type),
                schema_version=version,
            )


def current_policy(event_type: EventType) -> SchemaVersionPolicy:
    return SchemaVersionPolicy(
        event_type=event_type,
        current=CURRENT_EVENT_SCHEMA_VERSION,
        previous=SUPPORTED_EVENT_SCHEMA_VERSIONS[1:],
    )


ALL_CURRENT_POLICIES: dict[EventType, SchemaVersionPolicy] = {
    event_type: current_policy(event_type) for event_type in EventType
}
