"""Split definitions and holdout sealing (Phase 3, SPLIT1-SPLIT3).

Phase 3 may generate a detection-holdout dataset, but it must never compute or publish a
detection metric on it. The guard is enforced in code and tested; an access log records
generation and any attempted use without free text.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from immune.domain.evaluation import SplitDefinition, SplitPolicy
from immune.eval.config import load_splits, split_hash

SEAL_FILE = "SEAL.json"
ACCESS_LOG = "HOLDOUT_ACCESS.log"
LEARNING_PROTOCOL_FILE = "LEARNING_PROTOCOL.json"
AccessAction = Literal[
    "dataset_generated",
    "evaluation_refused",
    "seal_verified",
    "learning_holdout_opened",
    "learning_holdout_refused",
]


class HoldoutSealedError(RuntimeError):
    """Raised when code tries to evaluate a sealed or holdout split in Phase 3."""


def split_definition(name: str, splits: SplitPolicy | None = None) -> SplitDefinition:
    return (splits or load_splits()).get(name)


def is_holdout(name: str, splits: SplitPolicy | None = None) -> bool:
    definition = split_definition(name, splits)
    return definition.purpose in {"detection_holdout", "learning_holdout"}


def assert_evaluable(name: str, splits: SplitPolicy | None = None) -> None:
    resolved = splits or load_splits()
    definition = resolved.get(name)
    if definition.sealed or definition.purpose in {"detection_holdout", "learning_holdout"}:
        raise HoldoutSealedError(
            f"split {name!r} is sealed for Phase 3; open it only under the pre-registered "
            "Phase 4/7 unseal procedure"
        )


def log_access(
    dataset_dir: Path,
    *,
    action: AccessAction,
    actor_role: str,
    split: str,
) -> None:
    dataset_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "action": action,
        "actor_role": actor_role,
        "split": split,
        "logged_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    }
    with (dataset_dir / ACCESS_LOG).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def seal_dataset(
    dataset_dir: Path,
    *,
    dataset_id: str,
    manifest_hash: str,
    split: str,
    splits: SplitPolicy | None = None,
) -> dict[str, Any]:
    resolved = splits or load_splits()
    definition = resolved.get(split)
    if definition.purpose not in {"detection_holdout", "learning_holdout"}:
        raise ValueError(f"split {split!r} is not a holdout split")
    payload = {
        "dataset_id": dataset_id,
        "manifest_hash": manifest_hash,
        "split": split,
        "split_config_hash": split_hash(resolved),
        "sealed_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    }
    (dataset_dir / SEAL_FILE).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    log_access(
        dataset_dir,
        action="dataset_generated",
        actor_role="simulator",
        split=split,
    )
    return payload


def sealed_record(dataset_dir: Path) -> dict[str, Any] | None:
    path = dataset_dir / SEAL_FILE
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def verify_seal(dataset_dir: Path, *, manifest_hash: str) -> bool:
    record = sealed_record(dataset_dir)
    if record is None:
        return False
    return str(record.get("manifest_hash")) == manifest_hash


def open_learning_holdout(
    dataset_dir: Path,
    *,
    protocol_hash: str,
    signoff_role: str,
    splits: SplitPolicy | None = None,
) -> dict[str, Any]:
    """Open the learning holdout under a pre-registered protocol.

    The detection holdout is still refused: this function only accepts the
    ``learning_holdout`` split and always records an access-log entry. It is never called by
    the detection evaluation path.
    """
    resolved = splits or load_splits()
    definition = resolved.get("learning_holdout")
    if definition.purpose != "learning_holdout":
        raise HoldoutSealedError("the split is not the learning holdout")
    if not protocol_hash or len(protocol_hash) != 64:
        log_access(
            dataset_dir,
            action="learning_holdout_refused",
            actor_role=signoff_role or "eval_runner",
            split="learning_holdout",
        )
        raise HoldoutSealedError("a pre-registered protocol hash is required")
    if signoff_role not in {"evaluation_owner", "manager"}:
        log_access(
            dataset_dir,
            action="learning_holdout_refused",
            actor_role=signoff_role or "eval_runner",
            split="learning_holdout",
        )
        raise HoldoutSealedError("the protocol must be signed by the evaluation owner")
    if sealed_record(dataset_dir) is None:
        log_access(
            dataset_dir,
            action="learning_holdout_refused",
            actor_role=signoff_role,
            split="learning_holdout",
        )
        raise HoldoutSealedError("the learning holdout dataset is not sealed")
    dataset_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "split": "learning_holdout",
        "protocol_hash": protocol_hash,
        "signoff_role": signoff_role,
        "opened_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
    }
    (dataset_dir / LEARNING_PROTOCOL_FILE).write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    log_access(
        dataset_dir,
        action="learning_holdout_opened",
        actor_role=signoff_role,
        split="learning_holdout",
    )
    return record


def learning_holdout_opened(dataset_dir: Path, *, protocol_hash: str) -> bool:
    path = dataset_dir / LEARNING_PROTOCOL_FILE
    if not path.exists():
        return False
    record = json.loads(path.read_text(encoding="utf-8"))
    return str(record.get("protocol_hash")) == protocol_hash


__all__ = [
    "ACCESS_LOG",
    "LEARNING_PROTOCOL_FILE",
    "SEAL_FILE",
    "AccessAction",
    "HoldoutSealedError",
    "assert_evaluable",
    "is_holdout",
    "learning_holdout_opened",
    "log_access",
    "open_learning_holdout",
    "seal_dataset",
    "sealed_record",
    "split_definition",
    "verify_seal",
]
