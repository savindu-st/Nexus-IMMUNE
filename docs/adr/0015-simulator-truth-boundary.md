# ADR-0015 — Simulator truth boundary and dataset contract

**Status:** Accepted
**Date:** 2026-12-06
**Companions:** Architecture §9.1–9.3; ADR-0004; ADR-0009; ADR-0016

## Context

Phase 3 must measure detection honestly. That requires a physical world the engine cannot
see, an observed scan stream the engine does see, and a sealed truth store that cannot leak
into features, cases or detector inputs. The simulator also has to be reproducible from a
manifest so a report can be regenerated later.

## Decision

1. **Three layers, two ledgers.** The SimPy world owns physical stock and append-only
   physical mutations. The observed scan layer owns a separate observed ledger. IMMUNE's
   twin is a third reconstruction from the observed event stream. Missing scans, delays,
   duplicates, wrong scans and outages change only the observed layer; they never change
   physical truth.

2. **The simulator emits events, never ticks or engine writes.** Events use the frozen v1
   envelope and deterministic UUIDv5 IDs over `(run_id, source_id, source_seq)`. The clock
   module emits ticks. The simulator writes only `sim_truth`; it has no grant on
   `ingestion`, `twin`, `triage` or `audit`.

3. **Opening balances are events.** Stock that exists at t0 is emitted as an opening receipt
   and an immediate putaway with no physical/observed mutation. This lets the event-sourced
   twin start from the same physical position without a special-case state load.

4. **Noise profiles are versioned configuration.** `configs/noise/*.v1.yaml` records scan
   miss/delay/duplicate rates, sensor latency, wrong-scan rate, outage cadence and correction
   rate. Profile A is the tuning profile; profile B is the shifted evaluation profile.
   Synthetic demand is the default; M5 remains optional and is never downloaded at runtime.

5. **Every injection is explicit.** An injection has a deterministic ID, archetype, GTIN,
   location/zone, lot/serial when relevant, start/end, severity, value at risk and a strict
   parameter map. No free text, operator/device identifiers or notes are accepted.

6. **Datasets are immutable and addressable.** A dataset is generated once per
   `(scenario, seed, noise profile, split, code version)`. It contains Parquet files for
   events, physical balances, physical mutations, injections and episodes plus `config.json`
   and a canonical `manifest.json`. The manifest records SHA-256 per file, a truth hash over
   canonical truth rows, the code version, lock hash, schema/feature versions and source
   sequences. `generated_at` is excluded from the manifest hash.

7. **The truth store is append-only and sealed.** Migration `0013` adds
   `sim_truth.run/physical_balance/physical_balance_event/injection/episode/dataset_manifest`.
   History, injection, episode and manifest rows reject UPDATE/DELETE with
   `SIM_TRUTH_IMMUTABLE`. `immune_simulator` writes; `immune_eval` reads; `immune_app`,
   `immune_readonly`, `immune_control_writer` and `immune_audit` have no access. There is no
   foreign key from `sim_truth` into an engine schema.

## Consequences

- A missed scan cannot change the physical answer key; it only changes what the engine and
  the naive record observe.
- The same dataset can be replayed in memory and on PostgreSQL with the same canonical
  action-log hash.
- Truth is a separate schema and a separate manifest hash. A report that cannot name the
  dataset hash is incomplete.
- The simulator remains a model, not the truth of a real warehouse. The fidelity note and
  profile A/B sensitivity analysis state that limitation explicitly.
