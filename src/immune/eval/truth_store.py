"""Truth-store protocol and in-memory implementation.

The PostgreSQL implementation lives in ``immune.adapters.db.truth`` and implements the same
methods. Engine roles never receive this object or a grant on ``sim_truth``.
"""

from __future__ import annotations

from collections.abc import Sequence

from immune.application.ports import TruthStore
from immune.domain.evaluation import Episode, Injection, PhysicalBalanceRow


class InMemoryTruthStore:
    """Reference implementation used by the headless in-memory harness."""

    def __init__(self) -> None:
        self.runs: dict[str, dict[str, object]] = {}
        self.balances: dict[tuple[str, str, str, str], PhysicalBalanceRow] = {}
        self.mutations: list[object] = []
        self.injections: dict[str, list[Injection]] = {}
        self.episodes: dict[str, list[Episode]] = {}
        self.manifests: dict[str, tuple[str, str, str]] = {}

    def save_run(
        self,
        *,
        run_id: str,
        scenario: str,
        seed: int,
        dataset_id: str,
        manifest_hash: str,
        split: str,
    ) -> None:
        self.runs[run_id] = {
            "scenario": scenario,
            "seed": seed,
            "dataset_id": dataset_id,
            "manifest_hash": manifest_hash,
            "split": split,
        }

    def save_balances(self, rows: Sequence[PhysicalBalanceRow]) -> None:
        for row in rows:
            self.balances[(row.run_id, row.gtin, row.location_id, row.lot_id)] = row

    def append_mutations(self, rows: Sequence[object]) -> None:
        self.mutations.extend(rows)

    def append_injections(self, rows: Sequence[Injection]) -> None:
        for row in rows:
            bucket = self.injections.setdefault(row.run_id, [])
            if all(existing.injection_id != row.injection_id for existing in bucket):
                bucket.append(row)

    def append_episodes(self, rows: Sequence[Episode]) -> None:
        for row in rows:
            bucket = self.episodes.setdefault(row.run_id, [])
            if all(existing.episode_id != row.episode_id for existing in bucket):
                bucket.append(row)

    def save_manifest(
        self,
        *,
        dataset_id: str,
        run_id: str,
        manifest_hash: str,
        manifest: str,
    ) -> None:
        self.manifests[dataset_id] = (run_id, manifest_hash, manifest)

    def load_episodes(self, run_id: str) -> Sequence[Episode]:
        return tuple(self.episodes.get(run_id, []))

    def load_injections(self, run_id: str) -> Sequence[Injection]:
        return tuple(self.injections.get(run_id, []))


def persist_truth(store: TruthStore, dataset: object) -> None:
    """Persist a dataset's sealed truth through any ``TruthStore`` implementation."""
    from immune.eval.dataset import DatasetBundle

    if not isinstance(dataset, DatasetBundle):
        raise TypeError("persist_truth expects a DatasetBundle")
    store.save_run(
        run_id=dataset.run_id,
        scenario=dataset.scenario.name,
        seed=dataset.scenario.seed,
        dataset_id=dataset.dataset_id,
        manifest_hash=dataset.manifest.manifest_hash(),
        split=dataset.scenario.split,
    )
    store.save_balances(dataset.physical_balances)
    store.append_mutations(dataset.mutations)
    store.append_injections(dataset.injections)
    store.append_episodes(dataset.episodes)
    store.save_manifest(
        dataset_id=dataset.dataset_id,
        run_id=dataset.run_id,
        manifest_hash=dataset.manifest.manifest_hash(),
        manifest=dataset.manifest.model_dump_json(),
    )


__all__ = ["InMemoryTruthStore", "TruthStore", "persist_truth"]
