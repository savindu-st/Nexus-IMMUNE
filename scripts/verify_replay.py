#!/usr/bin/env python3
"""Phase 7 replay verification (REPRO3).

Run the same reduced campaign twice in different output directories and compare the
canonical action-log, evidence/scores and state hashes plus the campaign manifest hash
excluding wall-clock fields. The reduced matrix is not gate evidence; it exercises the
same code path.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from immune.eval.campaign import (
    CampaignSpec,
    campaign_manifest_hash,
    run_campaign,
)
from immune.eval.protocol import load_campaign_matrix, load_protocol

ROOT = Path(__file__).resolve().parents[1]


def _run(out_root: Path, workers: int) -> dict[str, object]:
    spec = CampaignSpec(
        protocol=load_protocol(ROOT / "configs/eval/phase7_protocol.v1.yaml"),
        matrix=load_campaign_matrix(ROOT / "configs/eval/phase7_campaign_smoke.v1.yaml"),
        out_root=out_root,
        sections=("calibration", "self"),
        workers=workers,
        resume=False,
        code_version_value="replay-verification",
        max_cells=3,
        folds=2,
        resamples=100,
    )
    result = run_campaign(spec)
    return {
        "manifest_hash": campaign_manifest_hash(result.manifest),
        "selected_arm": result.selected_arm,
        "calibrator_id": result.calibrator_id,
        "primary": result.primary.to_dict() if result.primary is not None else None,
        "cells": {
            outcome.task_id: {
                "status": outcome.status,
                "action_log_hash": outcome.cell.action_log_hash if outcome.cell else None,
                "state_hash": outcome.cell.state_hash if outcome.cell else None,
                "scores_hash": outcome.cell.scores_hash if outcome.cell else None,
            }
            for outcome in result.outcomes
        },
    }


def main() -> int:
    with (
        tempfile.TemporaryDirectory(prefix="immune-replay-") as first,
        tempfile.TemporaryDirectory(prefix="immune-replay-") as second,
    ):
        left = _run(Path(first), workers=1)
        right = _run(Path(second), workers=2)
    equal = left == right
    print(
        json.dumps(
            {"replay_equal": equal, "first": left, "second": right}, indent=2, sort_keys=True
        )
    )
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
