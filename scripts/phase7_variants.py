#!/usr/bin/env python3
"""Phase 7 variant-tag report (SHIFT2).

The frozen simulator uses the strict injection parameter map. This script reports the
available tags per archetype without adding an event field, truth column or new scenario.
Named held-out variants that do not exist in the frozen simulator are recorded as absent;
they are not invented.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from immune.eval.parquet import read_rows


def _datasets(root: Path, scenario: str, code_version: str) -> list[Path]:
    paths: list[Path] = []
    for directory in sorted(root.glob("ds-*")):
        manifest_path = directory / "manifest.json"
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("scenario") == scenario and manifest.get("code_version") == code_version:
            paths.append(directory)
    return paths


def build_report(root: Path, scenario: str, code_version: str) -> dict[str, Any]:
    datasets = _datasets(root, scenario, code_version)
    tags: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    injections = 0
    for directory in datasets:
        for row in read_rows(directory / "injections.parquet"):
            injections += 1
            archetype = str(row["archetype"])
            parameters = json.loads(str(row["parameters"]))
            for key, value in parameters.items():
                entry = tags[archetype].setdefault(
                    str(key), {"present": True, "values": [], "count": 0}
                )
                entry["count"] += 1
                if str(value) not in entry["values"]:
                    entry["values"].append(str(value))
    for archetype in tags:
        for key in tags[archetype]:
            tags[archetype][key]["values"] = sorted(tags[archetype][key]["values"])
    named_variants = [
        "partial_phantom_receipt",
        "legitimately_slow_putaway",
        "ambiguous_substitution",
        "sensor_outage",
        "quiet_night",
    ]
    return {
        "version": "phase7-variants.v1",
        "scenario": scenario,
        "code_version": code_version,
        "datasets": [path.name for path in datasets],
        "injections": injections,
        "tags": {key: dict(value) for key, value in sorted(tags.items())},
        "named_held_out_variants": {
            name: {"status": "not_run", "reason": "not_present_in_frozen_simulator"}
            for name in named_variants
        },
        "limitation": (
            "The frozen simulator exposes only the documented injection parameter keys. "
            "Named held-out variants require a simulator/protocol change and were not "
            "invented after the holdout unseal."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 7 variant-tag report")
    parser.add_argument("--datasets", type=Path, default=Path("artifacts/datasets"))
    parser.add_argument("--scenario", default="eval_calibration_powered")
    parser.add_argument("--code-version", default="17dd1f1")
    parser.add_argument("--out", type=Path, default=Path("artifacts/evidence/variants.json"))
    args = parser.parse_args(argv)
    report = build_report(args.datasets, args.scenario, args.code_version)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
