from __future__ import annotations

import json

import pytest

from immune.eval.splits import (
    DETECTION_UNSEAL_FILE,
    HoldoutSealedError,
    assert_evaluable,
    detection_holdout_opened,
    open_detection_holdout,
    seal_dataset,
)

pytestmark = [pytest.mark.unit, pytest.mark.phase7]

DATASET_ID = "ds-" + "a" * 20
MANIFEST_HASH = "b" * 64
TRUTH_HASH = "c" * 64
PROTOCOL_HASH = "d" * 64
SPLIT_HASH = "e" * 64
ARTIFACTS = {"baseline": "1" * 64, "calibrator": "2" * 64}


def _sealed(tmp_path) -> None:
    seal_dataset(
        tmp_path,
        dataset_id=DATASET_ID,
        manifest_hash=MANIFEST_HASH,
        split="detection_holdout",
    )


def test_detection_holdout_requires_both_signoff_roles(tmp_path) -> None:
    _sealed(tmp_path)
    with pytest.raises(HoldoutSealedError, match="evaluation_owner and project_owner"):
        open_detection_holdout(
            tmp_path,
            protocol_hash=PROTOCOL_HASH,
            signoff_roles=("evaluation_owner",),
            dataset_id=DATASET_ID,
            manifest_hash=MANIFEST_HASH,
            truth_hash=TRUTH_HASH,
            split_config_hash=SPLIT_HASH,
            code_version="test",
            artifact_hashes=ARTIFACTS,
        )
    log = (tmp_path / "HOLDOUT_ACCESS.log").read_text(encoding="utf-8")
    assert "detection_holdout_refused" in log


def test_detection_holdout_opens_exactly_once_and_logs_the_read(tmp_path) -> None:
    _sealed(tmp_path)
    record = open_detection_holdout(
        tmp_path,
        protocol_hash=PROTOCOL_HASH,
        signoff_roles=("evaluation_owner", "project_owner"),
        dataset_id=DATASET_ID,
        manifest_hash=MANIFEST_HASH,
        truth_hash=TRUTH_HASH,
        split_config_hash=SPLIT_HASH,
        code_version="test",
        artifact_hashes=ARTIFACTS,
    )
    assert record["dataset_id"] == DATASET_ID
    assert detection_holdout_opened(tmp_path, protocol_hash=PROTOCOL_HASH)
    with pytest.raises(HoldoutSealedError):
        assert_evaluable("detection_holdout")
    assert not detection_holdout_opened(tmp_path, protocol_hash="f" * 64)
    stored = json.loads((tmp_path / DETECTION_UNSEAL_FILE).read_text(encoding="utf-8"))
    assert stored["truth_hash"] == TRUTH_HASH
    with pytest.raises(HoldoutSealedError, match="one-way"):
        open_detection_holdout(
            tmp_path,
            protocol_hash=PROTOCOL_HASH,
            signoff_roles=("evaluation_owner", "project_owner"),
            dataset_id=DATASET_ID,
            manifest_hash=MANIFEST_HASH,
            truth_hash=TRUTH_HASH,
            split_config_hash=SPLIT_HASH,
            code_version="test",
            artifact_hashes=ARTIFACTS,
        )
    assert "detection_holdout_opened" in (tmp_path / "HOLDOUT_ACCESS.log").read_text(
        encoding="utf-8"
    )


def test_mismatched_identity_is_refused(tmp_path) -> None:
    _sealed(tmp_path)
    with pytest.raises(HoldoutSealedError, match="does not match"):
        open_detection_holdout(
            tmp_path,
            protocol_hash=PROTOCOL_HASH,
            signoff_roles=("evaluation_owner", "project_owner"),
            dataset_id=DATASET_ID,
            manifest_hash="f" * 64,
            truth_hash=TRUTH_HASH,
            split_config_hash=SPLIT_HASH,
            code_version="test",
            artifact_hashes=ARTIFACTS,
        )
