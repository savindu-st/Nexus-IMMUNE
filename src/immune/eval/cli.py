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
    scenario = replace(
        scenario,
        days=args.days,
        tick_minutes=args.tick_minutes,
        demand=replace(scenario.demand, sku_count=args.sku_count),
        injections_per_archetype=args.injections_per_archetype,
    )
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
            command.add_argument("--days", type=int, default=7)
            command.add_argument("--tick-minutes", type=int, default=5)
            command.add_argument("--sku-count", type=int, default=100)
            command.add_argument("--injections-per-archetype", type=int, default=1)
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
    detect.add_argument("--no-cache", action="store_true")
    detect.add_argument("--database-url", default=None)
    detect.set_defaults(handler=_cmd_detect)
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
