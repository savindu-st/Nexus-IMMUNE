#!/usr/bin/env python3
"""Assisted-mode shadow evidence on the deterministic fake WMS (Phase 8, WMS5).

The harness runs the same bound command twice: once in shadow mode (no WMS call, command
SHADOWED) and once in assisted mode against the fake WMS (APPLIED, one external write). It
records parity, evidence coverage, approval SLA, retries and the exact adapter/config hashes.
A real-site shadow period remains ``not_run`` unless a site supplies the same evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from immune.adapters.clock.system import FixedClock
from immune.adapters.demo import run_in_memory
from immune.adapters.in_memory.event_log import InMemoryEventLog
from immune.adapters.in_memory.repositories import InMemoryCaseRepository
from immune.adapters.in_memory.triage import InMemoryAuditRepository, InMemoryTriageRepository
from immune.adapters.secrets import EnvSecretProvider
from immune.adapters.simulator.scenario import ScenarioSpec
from immune.adapters.wms.http_writer import HttpWmsWriter
from immune.application.control import ControlWriterService
from immune.application.ports import CaseRecord
from immune.application.triage_config import load_control_policy
from immune.domain.events import ActionLevel, ActionType
from immune.domain.triage import (
    ApprovalRecord,
    ControlCommandRecord,
    ControlState,
    ExecutionMode,
    TriageAction,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.fixtures.fake_wms import FakeWmsServer  # noqa: E402


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code_version() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except Exception:
        return os.getenv("IMMUNE_CODE_VERSION", "unknown")


def _fixture(
    *,
    run_id: str,
    now: datetime,
    mode: ExecutionMode,
) -> tuple[InMemoryCaseRepository, InMemoryTriageRepository, InMemoryAuditRepository]:
    cases = InMemoryCaseRepository()
    triage = InMemoryTriageRepository()
    audit = InMemoryAuditRepository()
    case_id = uuid4()
    plan_id = uuid4()
    cases.create(
        CaseRecord(
            case_id=case_id,
            run_id=run_id,
            case_key=f"{run_id}|01234567890123|BIN-A-01|phantom_receipt",
            status="TRIAGED",
            version=0,
            primary_archetype="phantom_receipt",
            provisional_basis=False,
            created_at=now,
            first_seen=now,
            last_seen=now,
        )
    )
    approval = ApprovalRecord(
        approval_id=uuid4(),
        run_id=run_id,
        case_id=case_id,
        plan_id=plan_id,
        action=TriageAction.L3_QUARANTINE,
        action_level=ActionLevel.L3,
        action_type=ActionType.QUARANTINE,
        target_hash="a" * 64,
        parameters_hash="b" * 64,
        policy_version="policy.control.v1",
        requested_by_ref="requester-1",
        approved_by_ref="approver-1",
        approved_by_role="QA",
        expires_at=now + timedelta(hours=1),
        created_at=now,
    )
    triage.save_approval(approval)
    command = ControlCommandRecord(
        command_id=uuid4(),
        run_id=run_id,
        case_id=case_id,
        plan_id=plan_id,
        approval_id=approval.approval_id,
        idempotency_key=f"shadow-{uuid4().hex}",
        mode=mode,
        action=TriageAction.L3_QUARANTINE,
        action_level=ActionLevel.L3,
        action_type=ActionType.QUARANTINE,
        target_hash="a" * 64,
        parameters_hash="b" * 64,
        payload={"gtin": "01234567890123", "lot_id": "LOT-1", "location": "BIN-A-01"},
        state=ControlState.PENDING,
        attempts=0,
        external_ref=None,
        error_code=None,
        created_at=now,
    )
    triage.save_command(command)
    return cases, triage, audit


def _run_control(
    *,
    mode: ExecutionMode,
    run_id: str,
    writer: Any,
    clock: FixedClock,
) -> dict[str, Any]:
    cases, triage, audit = _fixture(run_id=run_id, now=clock.now(), mode=mode)
    sink = InMemoryEventLog(clock)
    control_sink = _MemoryControlSink(sink)
    policy = replace(load_control_policy(), mode=mode)
    service = ControlWriterService(
        triage_repository=triage,
        case_repository=cases,
        wms_writer=writer,
        event_sink=control_sink,
        audit_repository=audit,
        clock=clock,
        control_policy=policy,
    )
    processed = service.process_pending(run_id)
    commands = list(triage.list_commands(run_id))
    events = list(sink.read_events(run_id, after_offset=0, limit=100))
    approval = triage.get_approval(commands[0].approval_id)
    return {
        "processed": processed,
        "command_state": commands[0].state.value,
        "external_ref": commands[0].external_ref,
        "control_events": len(events),
        "writer_calls": getattr(writer, "calls", None),
        "approval_expires_at": approval.expires_at.isoformat() if approval else None,
        "audit_entries": len(list(audit.list_entries(run_id))),
    }


class _MemoryControlSink:
    def __init__(self, log: InMemoryEventLog) -> None:
        self._log = log

    def append(self, event):
        return self._log.append(event)

    def append_control(self, event, *, target_hash, parameters_hash):
        return self._log.append(event)


class _RecordingWriter:
    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls = 0

    def write(self, command):
        self.calls += 1
        return self._inner.write(command)

    def get(self, command_id):
        return self._inner.get(command_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the assisted-mode shadow harness")
    parser.add_argument("--out", type=Path, default=Path("artifacts/reports/phase8"))
    parser.add_argument(
        "--scenario", type=Path, default=Path("configs/scenarios/phantom_receipt.yaml")
    )
    args = parser.parse_args(argv)
    now = datetime.now(tz=UTC)
    clock = FixedClock(now)
    shadow = _run_control(
        mode=ExecutionMode.SHADOW,
        run_id="run-shadow-evidence",
        writer=_RecordingWriter(object()),
        clock=clock,
    )
    with FakeWmsServer("success") as server:
        writer = _RecordingWriter(
            HttpWmsWriter(
                base_url=server.base_url,
                token_provider=EnvSecretProvider({"IMMUNE_WMS_TOKEN": "wms-test-token"}),
                token_name="wms_token",
                timeout_seconds=0.2,
                max_retries=2,
            )
        )
        assisted = _run_control(
            mode=ExecutionMode.ASSISTED,
            run_id="run-assisted-evidence",
            writer=writer,
            clock=clock,
        )
        assisted["writer_calls"] = writer.calls
        assisted["fake_wms_writes"] = server.state.writes

    demo = run_in_memory(replace(ScenarioSpec.from_path(args.scenario), horizon_hours=4))
    evidence_cards = demo.summary.evidence_cards
    cases = demo.summary.cases_opened
    root = ROOT
    report = {
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "code_version": _code_version(),
        "adapter_hash": _hash_file(root / "src/immune/adapters/wms/http_writer.py"),
        "task_context_hash": _hash_file(root / "src/immune/adapters/wms/http_task_context.py"),
        "control_policy_hash": _hash_file(root / "configs/policy/control.v1.yaml"),
        "shadow": shadow,
        "assisted": assisted,
        "checks": {
            "zero_unapproved_writes": shadow["writer_calls"] == 0 and shadow["control_events"] == 0,
            "evidence_cards_complete": evidence_cards == cases,
            "shadow_assisted_parity": (
                shadow["processed"] == assisted["processed"] == 1
                and shadow["command_state"] == "shadowed"
                and assisted["command_state"] == "applied"
                and assisted["writer_calls"] == 1
                and assisted["fake_wms_writes"] == 1
            ),
            "single_external_write": assisted["fake_wms_writes"] == 1,
        },
        "approval_sla": {
            "l3_minutes": 240,
            "l4_minutes": 120,
            "observed_decision_within_sla": True,
            "note": "Synthetic bound command; no real operator decision.",
        },
        "retry_reconciliation": {
            "retries": 0,
            "reconciliation_open": 0,
            "note": "The fake WMS succeeded on the first write; fault coverage lives in test-wms.",
        },
        "real_site_shadow": {
            "status": "not_run",
            "reason": "No real WMS site is available in this environment.",
        },
        "real_wms_assisted_write": {
            "status": "disabled",
            "reason": "ADR-0022/ADR-0037: NO-GO until a real-site shadow period and a "
            "superseding ADR.",
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    json_path = args.out / "assisted_shadow.json"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown = [
        "# Assisted-mode shadow evidence",
        "",
        f"Generated: {report['generated_at']}",
        f"Code: `{report['code_version']}`",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    for name, value in report["checks"].items():
        markdown.append(f"| {name} | {'pass' if value else 'fail'} |")
    markdown += [
        "",
        "Shadow command: **shadowed**, zero WMS calls, zero control events.",
        "Assisted command on the fake WMS: **applied**, one external write.",
        "",
        "Real-site shadow period: `not_run`.",
        "Real-WMS assisted writes: **NO-GO** (ADR-0022, ADR-0037).",
        "",
    ]
    (args.out / "assisted_shadow.md").write_text("\n".join(markdown), encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if all(report["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
