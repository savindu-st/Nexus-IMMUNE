"""Run-manifest skeleton (architecture §9.8).

A manifest records the inputs that decide a run's result: scenario, seed, noise profile,
configuration hash, code version, container digests, dependency lock hash, model artifact
hashes, event/feature schema versions, feature window versions and source sequences.

Phase 0 generates the skeleton; Phase 3 fills dataset and artifact fields once the
evaluation harness exists. Wall-clock fields are excluded from the manifest hash.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from immune.application.canonical import canonical_json, sha256_hex
from immune.application.schema_versions import CURRENT_EVENT_SCHEMA_VERSION
from immune.domain.events import EventType


class RunManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest_version: Literal[1] = 1
    run_id: str
    scenario: str
    seed: int = Field(ge=0)
    noise_profile: str
    noise_profile_version: str
    config_hash: str
    code_version: str
    container_digests: dict[str, str] = Field(default_factory=dict)
    dependency_lock_hash: str | None = None
    model_artifact_hashes: dict[str, str] = Field(default_factory=dict)
    event_schema_versions: dict[str, int] = Field(
        default_factory=lambda: {
            event_type.value: CURRENT_EVENT_SCHEMA_VERSION for event_type in EventType
        }
    )
    feature_schema_versions: dict[str, int] = Field(default_factory=dict)
    feature_window_versions: dict[str, int] = Field(default_factory=dict)
    source_sequences: dict[str, int] = Field(default_factory=dict)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))


def hash_config(config: Any) -> str:
    """Stable SHA-256 of a configuration mapping (sorted JCS, no wall clock)."""
    return sha256_hex(canonical_json(config))


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def build_manifest(
    *,
    run_id: str,
    scenario: str,
    seed: int,
    noise_profile: str = "default",
    noise_profile_version: str = "v1",
    config: Any,
    code_version: str = "dev",
    lock_path: Path | None = None,
    container_digests: dict[str, str] | None = None,
    model_artifact_hashes: dict[str, str] | None = None,
    source_sequences: dict[str, int] | None = None,
) -> RunManifest:
    return RunManifest(
        run_id=run_id,
        scenario=scenario,
        seed=seed,
        noise_profile=noise_profile,
        noise_profile_version=noise_profile_version,
        config_hash=hash_config(config),
        code_version=code_version,
        dependency_lock_hash=hash_file(lock_path) if lock_path and lock_path.exists() else None,
        container_digests=container_digests or {},
        model_artifact_hashes=model_artifact_hashes or {},
        source_sequences=source_sequences or {},
    )


def write_manifest(manifest: RunManifest, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
