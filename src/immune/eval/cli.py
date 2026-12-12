"""Command-line entry point for the Phase 3 evaluation spine.

``immune-eval demo`` generates (or reuses) a two-day dataset, runs the in-memory harness,
runs the equal-budget baseline and writes JSON/Markdown reports. The holdout split is
generated and sealed by ``immune-eval dataset --split detection_holdout`` but never
evaluated here.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from immune.eval.config import (
    DEFAULT_BUDGET,
    DEFAULT_NOISE,
    DEFAULT_SCENARIO,
    DEFAULT_SPLITS,
    DEFAULT_TOLERANCES,
    load_budget,
    load_noise,
    load_scenario,
    load_splits,
    load_tolerances,
)
from immune.eval.dataset import (
    DatasetBundle,
    generate_dataset,
    load_dataset,
)
from immune.eval.detection import evaluate_detection
from immune.eval.detection_report import write_detection_report
from immune.eval.diagnostics import diagnose, write_diagnostics
from immune.eval.harness import EvaluationResult, run_in_memory, run_postgres
from immune.eval.learning import evaluate_learning, load_learning_protocol
from immune.eval.learning_report import write_learning_report
from immune.eval.query import query
from immune.eval.report import write_report
from immune.eval.splits import HoldoutSealedError, is_holdout, seal_dataset


def _summary(result: EvaluationResult, paths: dict[str, Path] | None) -> dict[str, Any]:
    payload = {
        "dataset_id": result.dataset.dataset_id,
        "run_id": result.dataset.run_id,
        "storage": result.storage,
        "cases": len(result.cases),
        "injections": len(result.dataset.injections),
        "episodes": len(result.dataset.episodes),
        "injection_only": result.metrics.injection_only.metrics.to_dict(),
        "all_truth": result.metrics.all_truth.metrics.to_dict(),
        "baseline": result.baseline.to_dict(),
        "action_log_hash": result.summary.action_log_hash,
        "state_hash": result.summary.state_hash,
    }
    if paths:
        payload["reports"] = {name: str(path) for name, path in paths.items()}
    return payload


def _run(
    dataset: DatasetBundle,
    *,
    database_url: str | None,
    out_root: Path,
    tolerances_path: Path | None,
    budget_path: Path | None,
) -> tuple[EvaluationResult, dict[str, Path]]:
    tolerances = load_tolerances(tolerances_path)
    budget = load_budget(budget_path)
    if database_url:
        result = run_postgres(
            dataset,
            database_url=database_url,
            tolerances=tolerances,
            budget=budget,
        )
        from immune.adapters.db.engine import create_database_engine
        from immune.adapters.db.truth import PostgresTruthStore
        from immune.eval.truth_store import persist_truth

        persist_truth(
            PostgresTruthStore(create_database_engine(database_url)),
            dataset,
        )
    else:
        result = run_in_memory(dataset, tolerances=tolerances, budget=budget)
    report_dir = out_root / "reports" / f"{dataset.run_id}-{dataset.dataset_id}"
    paths = write_report(result, out_dir=report_dir, tolerances=tolerances, budget=budget)
    return result, paths


def _cmd_dataset(args: argparse.Namespace) -> int:
    scenario = load_scenario(args.scenario)
    noise = load_noise(args.noise)
    tolerances = load_tolerances(args.tolerances)
    budget = load_budget(args.budget)
    splits = load_splits(args.splits)
    if args.split:
        scenario = replace(scenario, split=args.split)
    if args.run_id:
        scenario = replace(scenario, run_id=args.run_id)
    dataset = generate_dataset(
        scenario=scenario,
        noise=noise,
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    if is_holdout(dataset.scenario.split, splits):
        seal_dataset(
            dataset.directory,
            dataset_id=dataset.dataset_id,
            manifest_hash=dataset.manifest.manifest_hash(),
            split=dataset.scenario.split,
            splits=splits,
        )
    payload = {
        "dataset_id": dataset.dataset_id,
        "directory": str(dataset.directory),
        "split": dataset.scenario.split,
        "events": dataset.manifest.event_count,
        "ticks": dataset.manifest.tick_count,
        "injections": dataset.manifest.injection_count,
        "episodes": dataset.manifest.episode_count,
        "manifest_hash": dataset.manifest.manifest_hash(),
        "truth_hash": dataset.manifest.truth_hash,
        "sealed": is_holdout(dataset.scenario.split, splits),
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    scenario = load_scenario(args.scenario)
    if args.run_id:
        scenario = replace(scenario, run_id=args.run_id)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(args.noise),
        tolerances=load_tolerances(args.tolerances),
        budget=load_budget(args.budget),
        splits=load_splits(args.splits),
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    result, paths = _run(
        dataset,
        database_url=args.database_url,
        out_root=args.out,
        tolerances_path=args.tolerances,
        budget_path=args.budget,
    )
    print(json.dumps(_summary(result, paths), indent=2, sort_keys=True))
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.dataset)
    result, paths = _run(
        dataset,
        database_url=args.database_url,
        out_root=args.out,
        tolerances_path=args.tolerances,
        budget_path=args.budget,
    )
    print(json.dumps(_summary(result, paths), indent=2, sort_keys=True))
    return 0


def _cmd_perf(args: argparse.Namespace) -> int:
    scenario = load_scenario(args.scenario)
    overrides: dict[str, Any] = {}
    if args.days is not None:
        overrides["days"] = args.days
    if args.tick_minutes is not None:
        overrides["tick_minutes"] = args.tick_minutes
    if args.injections_per_archetype is not None:
        overrides["injections_per_archetype"] = args.injections_per_archetype
    if args.sku_count is not None:
        overrides["demand"] = replace(scenario.demand, sku_count=args.sku_count)
    scenario = replace(scenario, **overrides) if overrides else scenario
    started = time.perf_counter()
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(args.noise),
        tolerances=load_tolerances(args.tolerances),
        budget=load_budget(args.budget),
        splits=load_splits(args.splits),
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    generated = time.perf_counter()
    result = run_in_memory(
        dataset,
        tolerances=load_tolerances(args.tolerances),
        budget=load_budget(args.budget),
    )
    finished = time.perf_counter()
    events = max(1, dataset.manifest.event_count + dataset.manifest.tick_count)
    print(
        json.dumps(
            {
                "dataset_id": dataset.dataset_id,
                "days": scenario.days,
                "events": dataset.manifest.event_count,
                "ticks": dataset.manifest.tick_count,
                "generation_seconds": round(generated - started, 3),
                "evaluation_seconds": round(finished - generated, 3),
                "ms_per_event_including_ticks": round((finished - generated) * 1000.0 / events, 6),
                "action_log_hash": result.summary.action_log_hash,
                "injection_only": result.metrics.injection_only.metrics.to_dict(),
                "all_truth": result.metrics.all_truth.metrics.to_dict(),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_diagnostics(args: argparse.Namespace) -> int:
    tolerances = load_tolerances(args.tolerances)
    budget = load_budget(args.budget)
    splits = load_splits(args.splits)
    if args.dataset is not None:
        dataset = load_dataset(args.dataset)
    else:
        scenario = load_scenario(args.scenario)
        if args.run_id:
            scenario = replace(scenario, run_id=args.run_id)
        dataset = generate_dataset(
            scenario=scenario,
            noise=load_noise(args.noise),
            tolerances=tolerances,
            budget=budget,
            splits=splits,
            out_root=args.out / "datasets",
            cache=not args.no_cache,
        )
    training_dataset = generate_dataset(
        scenario=load_scenario(args.training_scenario),
        noise=load_noise(args.training_noise),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    task_context = None
    if args.task_context:
        from immune.adapters.wms.task_context import JsonTaskContext

        task_context = JsonTaskContext.from_path(args.task_context)
    case_identity_policy = None
    if getattr(args, "case_identity_config", None):
        from immune.application.triage_config import load_case_identity_policy

        case_identity_policy = load_case_identity_policy(args.case_identity_config)
    evaluation = evaluate_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=args.seed,
        task_context=task_context,
        case_identity_policy=case_identity_policy,
    )
    injection_episodes = tuple(
        episode for episode in dataset.episodes if episode.injection_id is not None
    )
    report = diagnose(
        cases=evaluation.cases,
        episodes=injection_episodes,
        metrics=evaluation.metrics.injection_only.metrics,
        tolerances=tolerances,
        zones=dataset.zones,
        results=evaluation.calibrated_results,
        labels=evaluation.labels,
        disabled_families=evaluation.tournament.get("disabled_families", ()),
        events=evaluation.phase3.events,
        run_end=dataset.scenario.run_end,
    )
    report["dataset_id"] = dataset.dataset_id
    report["run_id"] = dataset.run_id
    report["split"] = dataset.scenario.split
    report["seed"] = dataset.scenario.seed
    report["scope"] = "injection_only"
    report["holdout_read"] = False
    report_dir = (
        args.out
        / "reports"
        / "improvements"
        / "diagnostics"
        / f"{dataset.run_id}-{dataset.dataset_id}"
    )
    paths = write_diagnostics(report, out_dir=report_dir)
    payload = {
        "dataset_id": dataset.dataset_id,
        "run_id": dataset.run_id,
        "split": dataset.scenario.split,
        "scope": "injection_only",
        "buckets": report["buckets"],
        "reconciliation": report["reconciliation"],
        "duplicates": report["duplicates"]["duplicate_cases"],
        "fn_causes": report["fn_coverage"]["causes"],
        "reports": {name: str(path) for name, path in paths.items()},
    }
    print(json.dumps(payload, indent=2, sort_keys=True))
    if args.strict and not (
        report["reconciliation"]["counts_match"] and report["reconciliation"]["metric_counts_match"]
    ):
        return 1
    return 0


def _cmd_query(args: argparse.Namespace) -> int:
    rows = query(args.dataset, args.sql, matches=args.matches)
    print(json.dumps(rows, indent=2, default=str))
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    scenario = load_scenario(args.scenario)
    if args.run_id:
        from dataclasses import replace as _replace

        scenario = _replace(scenario, run_id=args.run_id)
    tolerances = load_tolerances(args.tolerances)
    budget = load_budget(args.budget)
    splits = load_splits(args.splits)
    task_context = None
    if args.task_context:
        from immune.adapters.wms.task_context import JsonTaskContext

        task_context = JsonTaskContext.from_path(args.task_context)
    case_identity_policy = None
    if getattr(args, "case_identity_config", None):
        from immune.application.triage_config import load_case_identity_policy

        case_identity_policy = load_case_identity_policy(args.case_identity_config)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(args.noise),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    training_scenario = load_scenario(args.training_scenario)
    training_dataset = generate_dataset(
        scenario=training_scenario,
        noise=load_noise(args.training_noise),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    evaluation = evaluate_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=args.seed,
        task_context=task_context,
        case_identity_policy=case_identity_policy,
    )
    from immune.adapters.artifacts import LocalArtifactStore
    from immune.detectors.innate import innate_artifact_bytes

    artifact_store = LocalArtifactStore(args.out / "detector-artifacts")
    baseline_ref = artifact_store.put(evaluation.baseline.to_bytes(), media_type="application/json")
    if baseline_ref.digest != f"sha256:{evaluation.baseline.artifact_id}":
        raise ValueError("baseline artifact bytes do not match the content hash")
    innate_ref = artifact_store.put(
        innate_artifact_bytes(),
        media_type="application/json",
    )
    if innate_ref.digest != f"sha256:{evaluation.innate_manifest.artifact_id}":
        raise ValueError("innate artifact bytes do not match the content hash")
    paths = write_detection_report(evaluation, out_root=args.out)
    if args.database_url:
        from immune.adapters.clock.system import FixedClock
        from immune.adapters.db.detection import PostgresDetectionAlarmRepository
        from immune.adapters.db.engine import create_database_engine
        from immune.adapters.db.learning import PostgresLearningRepository
        from immune.adapters.db.repositories import PostgresCaseRepository
        from immune.application.detection import ArtifactRegistry, DetectionAlarmService

        engine = create_database_engine(args.database_url)
        alarm_repository = PostgresDetectionAlarmRepository(engine)
        case_repository = PostgresCaseRepository(engine)
        registry = ArtifactRegistry(alarm_repository)
        registry.register(evaluation.baseline.registry_manifest)
        registry.register(evaluation.innate_manifest)
        registry.promote(
            family="baseline",
            artifact_id=evaluation.baseline.artifact_id,
            version=evaluation.baseline.manifest.version,
            reason_code="bootstrap",
            actor_role="system",
            at=dataset.scenario.run_end,
        )
        registry.promote(
            family="innate",
            artifact_id=evaluation.innate_manifest.artifact_id,
            version=evaluation.innate_manifest.version,
            reason_code="bootstrap",
            actor_role="system",
            at=dataset.scenario.run_end,
        )
        learning_repository = PostgresLearningRepository(engine)

        def family_state(run_id: str, family: str) -> str:
            state = learning_repository.get_family_state(run_id, family)
            return state.state.value if state is not None else "active"

        service = DetectionAlarmService(
            alarm_repository,
            case_repository,
            FixedClock(dataset.scenario.run_end),
            family_state_lookup=family_state,
        )
        for alarm in evaluation.alarms:
            service.record(
                run_id=alarm.run_id,
                result=alarm.result,
                raised_at=alarm.raised_at,
            )
    payload = evaluation.summary()
    payload["task_context"] = "configured" if task_context is not None else "degraded"
    payload["persistence"] = "postgresql" if args.database_url else "memory"
    payload["reports"] = {name: str(path) for name, path in paths.items()}
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    return 0


def _cmd_triage_curve(args: argparse.Namespace) -> int:
    from immune.application.triage_config import load_cost_policy, load_valuation_policy
    from immune.eval.triage import triage_curve, write_curve

    scenario = load_scenario(args.scenario)
    if args.run_id:
        scenario = replace(scenario, run_id=args.run_id)
    if args.scenario_seed is not None:
        scenario = replace(scenario, seed=args.scenario_seed)
    tolerances = load_tolerances(args.tolerances)
    budget = load_budget(args.budget)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(args.noise),
        tolerances=tolerances,
        budget=budget,
        splits=load_splits(args.splits),
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    training_dataset = generate_dataset(
        scenario=load_scenario(args.training_scenario),
        noise=load_noise(args.training_noise),
        tolerances=tolerances,
        budget=budget,
        splits=load_splits(args.splits),
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    evaluation = evaluate_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=args.seed,
    )
    curve = triage_curve(
        scenario=dataset.scenario,
        episodes=dataset.episodes,
        cases=evaluation.cases,
        budget=budget,
        valuation=load_valuation_policy(args.valuation),
        costs=load_cost_policy(),
        budget_minutes=evaluation.phase3.baseline.budget_minutes,
        seed=args.seed,
        tolerances=tolerances,
        zones=dataset.zones,
        legacy_inputs=args.legacy_inputs,
    )
    paths = write_curve(
        curve,
        args.out / "reports" / "triage" / f"{dataset.run_id}-{dataset.dataset_id}",
    )
    payload = curve.to_dict()
    payload["dataset_id"] = dataset.dataset_id
    payload["reports"] = {name: str(path) for name, path in paths.items()}
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _cmd_campaign(args: argparse.Namespace) -> int:
    from immune.eval.campaign import CampaignSpec, run_campaign
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    protocol = load_protocol(args.protocol)
    matrix = load_campaign_matrix(args.matrix)
    sections: tuple[str, ...]
    if args.holdout:
        sections = ("calibration", "self", "holdout")
    elif args.calibration_only:
        sections = ("calibration", "self")
    elif args.shift_only:
        sections = ("shift",)
    else:
        sections = ("calibration", "self", "shift")
    if args.sections:
        sections = tuple(value.strip() for value in args.sections.split(",") if value.strip())
    spec = CampaignSpec(
        protocol=protocol,
        matrix=matrix,
        out_root=args.out,
        sections=sections,
        workers=args.workers,
        resume=args.resume,
        dry_run=args.dry_run,
        holdout=args.holdout,
        signoff_roles=tuple(args.signoff_role or ()),
        code_version_value=args.code_version,
        max_cells=args.max_cells,
        resamples=args.resamples,
        bootstrap_seed=args.seed,
        folds=args.folds,
    )
    result = run_campaign(spec)
    payload = result.to_dict()
    payload["reports"] = {name: str(path) for name, path in result.report_paths.items()}
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    return 0


def _cmd_holdout_prepare(args: argparse.Namespace) -> int:
    from immune.eval.campaign import prepare_holdout
    from immune.eval.protocol import load_campaign_matrix, load_protocol

    power = prepare_holdout(
        protocol=load_protocol(args.protocol),
        matrix=load_campaign_matrix(args.matrix),
        out_root=args.out,
        code_version_value=args.code_version,
        injections_per_archetype=args.injections_per_archetype,
        authorized=args.authorize_holdout,
    )
    print(json.dumps(power, indent=2, sort_keys=True, default=str))
    return 0


def _cmd_holdout_bind(args: argparse.Namespace) -> int:
    from immune.eval.campaign import bind_holdout_identity
    from immune.eval.config import load_splits, split_hash

    power = json.loads(args.power.read_text(encoding="utf-8"))
    protocol = bind_holdout_identity(
        protocol_path=args.protocol,
        power=power,
        split_hash_value=split_hash(load_splits(args.splits)),
    )
    print(json.dumps(protocol.to_dict(), indent=2, sort_keys=True))
    return 0


def _cmd_holdout_unseal(args: argparse.Namespace) -> int:
    from immune.eval.config import load_splits, split_hash
    from immune.eval.dataset import MANIFEST_FILE
    from immune.eval.manifest import read_dataset_manifest
    from immune.eval.protocol import load_protocol
    from immune.eval.splits import open_detection_holdout

    protocol = load_protocol(args.protocol)
    protocol.require_frozen()
    if not protocol.holdout_identity_frozen():
        raise ValueError("the holdout identity is not bound in the protocol")
    manifest = read_dataset_manifest(args.dataset / MANIFEST_FILE)
    identity = protocol.holdout_identity()
    index = identity["dataset_ids"].index(manifest.dataset_id)
    if identity["manifest_hashes"][index] != manifest.manifest_hash():
        raise ValueError("the dataset manifest does not match the frozen protocol identity")
    if identity["truth_hashes"][index] != manifest.truth_hash:
        raise ValueError("the dataset truth hash does not match the frozen protocol identity")
    artifact_hashes: dict[str, str] = {}
    for value in args.artifact or ():
        name, _, digest = value.partition("=")
        if not name or len(digest) != 64:
            raise ValueError("artifact hashes use name=64-character-sha256")
        artifact_hashes[name] = digest
    record = open_detection_holdout(
        args.dataset,
        protocol_hash=protocol.protocol_hash(),
        signoff_roles=tuple(args.signoff_role or ()),
        dataset_id=manifest.dataset_id,
        manifest_hash=manifest.manifest_hash(),
        truth_hash=manifest.truth_hash,
        split_config_hash=split_hash(load_splits(args.splits)),
        code_version=identity["code_version"],
        artifact_hashes=artifact_hashes,
        splits=load_splits(args.splits),
    )
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


def _cmd_holdout_status(args: argparse.Namespace) -> int:
    from immune.eval.splits import DETECTION_UNSEAL_FILE, sealed_record

    record = None
    path = args.dataset / DETECTION_UNSEAL_FILE
    if path.exists():
        record = json.loads(path.read_text(encoding="utf-8"))
    seal = sealed_record(args.dataset)
    print(
        json.dumps(
            {"sealed": seal, "unsealed": record, "definition": "detection_holdout"},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_learning_eval(args: argparse.Namespace) -> int:
    from immune.application.learning_config import load_learning_policy
    from immune.application.triage_config import load_triage_policy
    from immune.domain.learning import LearningMode, canonical_hash

    scenario = load_scenario(args.scenario)
    if args.run_id:
        scenario = replace(scenario, run_id=args.run_id)
    tolerances = load_tolerances(args.tolerances)
    budget = load_budget(args.budget)
    splits = load_splits(args.splits)
    dataset = generate_dataset(
        scenario=scenario,
        noise=load_noise(args.noise),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    training_dataset = generate_dataset(
        scenario=load_scenario(args.training_scenario),
        noise=load_noise(args.training_noise),
        tolerances=tolerances,
        budget=budget,
        splits=splits,
        out_root=args.out / "datasets",
        cache=not args.no_cache,
    )
    evaluation = evaluate_detection(
        dataset,
        training_dataset=training_dataset,
        tolerances=tolerances,
        budget=budget,
        seed=args.seed,
    )
    protocol = load_learning_protocol(args.protocol)
    policy = load_learning_policy(args.learning_policy)
    if args.learning_mode:
        mode = LearningMode(args.learning_mode)
        policy = replace(
            policy.with_mode(mode),
            config_hash=canonical_hash(policy.with_mode(mode).canonical_dict()),
        )
    triage_policy = load_triage_policy()
    learning = evaluate_learning(
        evaluation,
        protocol=protocol,
        learning_policy=policy,
        audit_policy=policy.audit,
        audit_reserve_share=triage_policy.audit_reserve_share,
        controller_minutes=triage_policy.controller_minutes,
        open_holdout=args.open_holdout,
        signoff_role=args.signoff_role,
    )
    paths = write_learning_report(learning, out_root=args.out)
    payload = learning.to_dict()
    payload["reports"] = {name: str(path) for name, path in paths.items()}
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="IMMUNE Phase 3 evaluation spine")
    sub = parser.add_subparsers(dest="command", required=True)
    common = {
        "scenario": DEFAULT_SCENARIO,
        "noise": DEFAULT_NOISE,
        "tolerances": DEFAULT_TOLERANCES,
        "splits": DEFAULT_SPLITS,
        "budget": DEFAULT_BUDGET,
    }
    for name in ("dataset", "demo", "perf"):
        command = sub.add_parser(name)
        command.add_argument("--scenario", type=Path, default=common["scenario"])
        command.add_argument("--noise", type=Path, default=common["noise"])
        command.add_argument("--tolerances", type=Path, default=common["tolerances"])
        command.add_argument("--splits", type=Path, default=common["splits"])
        command.add_argument("--budget", type=Path, default=common["budget"])
        command.add_argument("--out", type=Path, default=Path("artifacts"))
        command.add_argument("--run-id", default=None)
        command.add_argument("--no-cache", action="store_true")
        if name == "dataset":
            command.add_argument("--split", default=None)
            command.set_defaults(handler=_cmd_dataset)
        elif name == "demo":
            command.add_argument("--database-url", default=None)
            command.set_defaults(handler=_cmd_demo)
        else:
            command.add_argument("--days", type=int, default=None)
            command.add_argument("--tick-minutes", type=int, default=None)
            command.add_argument("--sku-count", type=int, default=None)
            command.add_argument("--injections-per-archetype", type=int, default=None)
            command.set_defaults(handler=_cmd_perf)
    run = sub.add_parser("run")
    run.add_argument("--dataset", type=Path, required=True)
    run.add_argument("--out", type=Path, default=Path("artifacts"))
    run.add_argument("--tolerances", type=Path, default=common["tolerances"])
    run.add_argument("--budget", type=Path, default=common["budget"])
    run.add_argument("--database-url", default=None)
    run.set_defaults(handler=_cmd_run)
    query_parser = sub.add_parser("query")
    query_parser.add_argument("--dataset", type=Path, required=True)
    query_parser.add_argument("--matches", type=Path, default=None)
    query_parser.add_argument("--sql", required=True)
    query_parser.set_defaults(handler=_cmd_query)
    detect = sub.add_parser("detect")
    detect.add_argument("--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml"))
    detect.add_argument(
        "--training-scenario",
        type=Path,
        default=Path("configs/scenarios/eval_legitimate.yaml"),
    )
    detect.add_argument("--noise", type=Path, default=common["noise"])
    detect.add_argument(
        "--training-noise", type=Path, default=Path("configs/noise/profile-clean.v1.yaml")
    )
    detect.add_argument("--tolerances", type=Path, default=common["tolerances"])
    detect.add_argument("--splits", type=Path, default=common["splits"])
    detect.add_argument("--budget", type=Path, default=common["budget"])
    detect.add_argument("--out", type=Path, default=Path("artifacts"))
    detect.add_argument("--run-id", default=None)
    detect.add_argument("--seed", type=int, default=17)
    detect.add_argument("--task-context", type=Path, default=None)
    detect.add_argument("--case-identity-config", type=Path, default=None)
    detect.add_argument("--no-cache", action="store_true")
    detect.add_argument("--database-url", default=None)
    detect.set_defaults(handler=_cmd_detect)
    diagnostics = sub.add_parser("diagnostics")
    diagnostics.add_argument(
        "--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml")
    )
    diagnostics.add_argument(
        "--training-scenario",
        type=Path,
        default=Path("configs/scenarios/eval_legitimate.yaml"),
    )
    diagnostics.add_argument("--noise", type=Path, default=common["noise"])
    diagnostics.add_argument(
        "--training-noise", type=Path, default=Path("configs/noise/profile-clean.v1.yaml")
    )
    diagnostics.add_argument("--tolerances", type=Path, default=common["tolerances"])
    diagnostics.add_argument("--splits", type=Path, default=common["splits"])
    diagnostics.add_argument("--budget", type=Path, default=common["budget"])
    diagnostics.add_argument("--out", type=Path, default=Path("artifacts"))
    diagnostics.add_argument("--dataset", type=Path, default=None)
    diagnostics.add_argument("--run-id", default=None)
    diagnostics.add_argument("--seed", type=int, default=17)
    diagnostics.add_argument("--task-context", type=Path, default=None)
    diagnostics.add_argument("--case-identity-config", type=Path, default=None)
    diagnostics.add_argument("--no-cache", action="store_true")
    diagnostics.add_argument("--strict", action="store_true")
    diagnostics.set_defaults(handler=_cmd_diagnostics)
    triage = sub.add_parser("triage-curve")
    triage.add_argument("--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml"))
    triage.add_argument(
        "--training-scenario",
        type=Path,
        default=Path("configs/scenarios/eval_legitimate.yaml"),
    )
    triage.add_argument("--noise", type=Path, default=common["noise"])
    triage.add_argument(
        "--training-noise", type=Path, default=Path("configs/noise/profile-clean.v1.yaml")
    )
    triage.add_argument("--tolerances", type=Path, default=common["tolerances"])
    triage.add_argument("--splits", type=Path, default=common["splits"])
    triage.add_argument("--budget", type=Path, default=common["budget"])
    triage.add_argument("--valuation", type=Path, default=Path("configs/eval/valuation.v1.yaml"))
    triage.add_argument("--out", type=Path, default=Path("artifacts"))
    triage.add_argument("--run-id", default=None)
    triage.add_argument("--seed", type=int, default=17)
    triage.add_argument("--scenario-seed", type=int, default=None)
    triage.add_argument("--legacy-inputs", action="store_true")
    triage.add_argument("--no-cache", action="store_true")
    triage.set_defaults(handler=_cmd_triage_curve)
    learning = sub.add_parser("learning-eval")
    learning.add_argument("--scenario", type=Path, default=Path("configs/scenarios/eval_demo.yaml"))
    learning.add_argument(
        "--training-scenario",
        type=Path,
        default=Path("configs/scenarios/eval_legitimate.yaml"),
    )
    learning.add_argument("--noise", type=Path, default=common["noise"])
    learning.add_argument(
        "--training-noise", type=Path, default=Path("configs/noise/profile-clean.v1.yaml")
    )
    learning.add_argument("--tolerances", type=Path, default=common["tolerances"])
    learning.add_argument("--splits", type=Path, default=common["splits"])
    learning.add_argument("--budget", type=Path, default=common["budget"])
    learning.add_argument(
        "--protocol", type=Path, default=Path("configs/eval/learning_protocol.v1.yaml")
    )
    learning.add_argument(
        "--learning-policy", type=Path, default=Path("configs/policy/learning.v1.yaml")
    )
    learning.add_argument("--learning-mode", choices=["frozen", "learning"], default="learning")
    learning.add_argument("--open-holdout", action="store_true")
    learning.add_argument("--signoff-role", default=None)
    learning.add_argument("--out", type=Path, default=Path("artifacts"))
    learning.add_argument("--run-id", default=None)
    learning.add_argument("--seed", type=int, default=17)
    learning.add_argument("--no-cache", action="store_true")
    learning.set_defaults(handler=_cmd_learning_eval)
    campaign = sub.add_parser("campaign")
    campaign.add_argument(
        "--protocol", type=Path, default=Path("configs/eval/phase7_protocol.v1.yaml")
    )
    campaign.add_argument(
        "--matrix", type=Path, default=Path("configs/eval/phase7_campaign.v1.yaml")
    )
    campaign.add_argument("--out", type=Path, default=Path("artifacts"))
    campaign.add_argument("--workers", type=int, default=1)
    campaign.add_argument("--resume", action="store_true")
    campaign.add_argument("--dry-run", action="store_true")
    campaign.add_argument("--calibration-only", action="store_true")
    campaign.add_argument("--shift-only", action="store_true")
    campaign.add_argument("--holdout", action="store_true")
    campaign.add_argument("--signoff-role", action="append", default=None)
    campaign.add_argument("--code-version", default=None)
    campaign.add_argument("--max-cells", type=int, default=None)
    campaign.add_argument("--resamples", type=int, default=2000)
    campaign.add_argument("--seed", type=int, default=7)
    campaign.add_argument("--folds", type=int, default=None)
    campaign.add_argument("--sections", default=None)
    campaign.set_defaults(handler=_cmd_campaign)
    holdout_prepare = sub.add_parser("holdout-prepare")
    holdout_prepare.add_argument(
        "--protocol", type=Path, default=Path("configs/eval/phase7_protocol.v1.yaml")
    )
    holdout_prepare.add_argument(
        "--matrix", type=Path, default=Path("configs/eval/phase7_campaign.v1.yaml")
    )
    holdout_prepare.add_argument("--out", type=Path, default=Path("artifacts"))
    holdout_prepare.add_argument("--code-version", default=None)
    holdout_prepare.add_argument("--injections-per-archetype", type=int, default=None)
    holdout_prepare.add_argument("--authorize-holdout", action="store_true")
    holdout_prepare.set_defaults(handler=_cmd_holdout_prepare)
    holdout_bind = sub.add_parser("holdout-bind")
    holdout_bind.add_argument("--protocol", type=Path, required=True)
    holdout_bind.add_argument("--power", type=Path, required=True)
    holdout_bind.add_argument("--splits", type=Path, default=Path("configs/eval/splits.v1.yaml"))
    holdout_bind.set_defaults(handler=_cmd_holdout_bind)
    holdout_unseal = sub.add_parser("holdout-unseal")
    holdout_unseal.add_argument("--protocol", type=Path, required=True)
    holdout_unseal.add_argument("--dataset", type=Path, required=True)
    holdout_unseal.add_argument("--signoff-role", action="append", default=None)
    holdout_unseal.add_argument("--artifact", action="append", default=None)
    holdout_unseal.add_argument("--splits", type=Path, default=Path("configs/eval/splits.v1.yaml"))
    holdout_unseal.set_defaults(handler=_cmd_holdout_unseal)
    holdout_status = sub.add_parser("holdout-status")
    holdout_status.add_argument("--dataset", type=Path, required=True)
    holdout_status.set_defaults(handler=_cmd_holdout_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except HoldoutSealedError as exc:
        print(f"holdout sealed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
