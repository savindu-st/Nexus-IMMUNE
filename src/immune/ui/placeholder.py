"""Minimal Phase 5 triage UI.

The UI calls the versioned Query API only; it never imports the domain, application or
adapters. It shows the case queue, plan/capacity math, pending approvals, evidence,
action tasks and the provisional/final marker. The full product UI arrives in Phase 8.
"""

from __future__ import annotations

import html
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

QUERY_URL = os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000")
RUN_ID = os.getenv("IMMUNE_RUN_ID", "run-2026-01-05-a")

STYLE = """
body{font-family:ui-sans-serif,system-ui,sans-serif;background:#0b1120;color:#e2e8f0;
margin:0;padding:2rem;line-height:1.5}
main{max-width:70rem;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 .25rem}
h2{font-size:1.1rem;margin:2rem 0 .5rem;color:#cbd5e1}
a{color:#38bdf8;text-decoration:none}
a:hover{text-decoration:underline}
table{width:100%;border-collapse:collapse;background:#0f172a;border:1px solid #1e293b}
th,td{padding:.6rem .75rem;text-align:left;border-bottom:1px solid #1e293b;font-size:.9rem}
th{color:#94a3b8;font-weight:600}
.card{background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:1rem;margin:.75rem 0}
.badge{display:inline-block;padding:.1rem .5rem;border-radius:999px;font-size:.75rem;
border:1px solid #334155;color:#cbd5e1}
.provisional{background:#422006;border-color:#a16207;color:#fde68a}
.final{background:#052e16;border-color:#166534;color:#bbf7d0}
.error{background:#450a0a;border-color:#991b1b;color:#fecaca;padding:1rem;border-radius:8px}
code{color:#38bdf8}
"""


def _fetch_json(path: str) -> Any:
    request = Request(
        QUERY_URL.rstrip("/") + path,
        headers={"X-Immune-Demo-Role": "viewer", "Accept": "application/json"},
    )
    with urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def _page(title: str, body: str) -> bytes:
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>{STYLE}</style></head>"
        f'<body><main><h1>IMMUNE</h1><p class="badge">Phase 5 triage and control</p>'
        f"{body}</main></body></html>"
    ).encode()


def _badge(provisional: bool) -> str:
    if provisional:
        return '<span class="badge provisional">provisional</span>'
    return '<span class="badge final">final</span>'


def render_learning(report: dict[str, Any]) -> str:
    mode = html.escape(str(report.get("mode") or "frozen"))
    mode_class = "final" if mode == "learning" else "provisional"
    rows = "".join(
        "<tr>"
        f"<td><code>{html.escape(str(row.get('family') or ''))}</code></td>"
        f"<td>{html.escape(str(row.get('artifact_id') or '')[:12])}</td>"
        f"<td>{html.escape(str(row.get('tp') or 0))}</td>"
        f"<td>{html.escape(str(row.get('fp') or 0))}</td>"
        f"<td>{html.escape(str(row.get('excluded') or 0))}</td>"
        f"<td>{html.escape(str(row.get('fitness') or ''))}</td>"
        f"<td>{html.escape(str(row.get('cost_fitness') or ''))}</td>"
        "</tr>"
        for row in report.get("fitness", [])
    )
    fitness = (
        "<h2>Fitness</h2><table><thead><tr><th>Family</th><th>Artifact</th><th>TP</th>"
        "<th>FP</th><th>Excluded</th><th>Count fitness</th><th>Cost fitness</th></tr>"
        "</thead><tbody>" + rows + "</tbody></table>"
        if rows
        else "<h2>Fitness</h2><p>No labels applied yet.</p>"
    )
    memory_rows = "".join(
        "<tr>"
        f"<td><code>{html.escape(str(row.get('archetype_family') or ''))}</code></td>"
        f"<td>{html.escape(str(row.get('detector_family') or ''))}</td>"
        f"<td>{html.escape(str(row.get('zone_key') or ''))}</td>"
        f"<td>{html.escape(str(row.get('hit_count') or 0))}</td>"
        f"<td>{html.escape(str(row.get('severity_uplift') or '0'))}</td>"
        f"<td>{html.escape(str(row.get('prefill_action') or '—'))}</td>"
        "</tr>"
        for row in report.get("memory", [])
    )
    memory = (
        "<h2>Signature memory</h2><table><thead><tr><th>Archetype</th><th>Detector</th>"
        "<th>Zone</th><th>Hits</th><th>Uplift</th><th>Prefill</th></tr></thead><tbody>"
        + memory_rows
        + "</tbody></table>"
        if memory_rows
        else "<h2>Signature memory</h2><p>No recurrence recorded.</p>"
    )
    checkpoint_rows = "".join(
        "<tr>"
        f"<td><code>{html.escape(str(row.get('checkpoint_id') or '')[:8])}</code></td>"
        f"<td>{html.escape(str(row.get('simulated_day') or ''))}</td>"
        f"<td>{html.escape(str(row.get('status') or ''))}</td>"
        f"<td>{html.escape(str(row.get('candidates_evaluated') or 0))}</td>"
        f"<td>{html.escape(str((row.get('summary') or {}).get('promoted') or []))}</td>"
        "</tr>"
        for row in report.get("checkpoints", [])
    )
    checkpoints = (
        "<h2>Checkpoints</h2><table><thead><tr><th>Checkpoint</th><th>Day</th>"
        "<th>Status</th><th>Candidates</th><th>Promoted</th></tr></thead><tbody>"
        + checkpoint_rows
        + "</tbody></table>"
        if checkpoint_rows
        else "<h2>Checkpoints</h2><p>No checkpoint crossed yet.</p>"
    )
    censoring = report.get("censoring") or {}
    audit = report.get("audit") or {}
    ipw = audit.get("ipw") or {}
    coverage = audit.get("coverage") or {}
    return (
        f'<p><a href="/">← Cases</a> · <span class="badge {mode_class}">mode: {mode}</span></p>'
        f"<p>Policy <code>{html.escape(str(report.get('policy_version') or ''))}</code> · "
        f"config hash <code>{html.escape(str(report.get('config_hash') or '')[:16])}</code></p>"
        + fitness
        + memory
        + checkpoints
        + "<h2>Labels and censoring</h2>"
        + f"<p>Open cases: {html.escape(str(censoring.get('open_cases', 0)))} · "
        + f"censored: {html.escape(str(censoring.get('censored', 0)))} · "
        + f"labelled credits: {html.escape(str(censoring.get('labelled', 0)))}</p>"
        + "<h2>Random audits</h2>"
        + (
            f"<p>Planned {html.escape(str(coverage.get('planned', 0)))} · "
            f"completed {html.escape(str(coverage.get('completed', 0)))} · "
            f"coverage {html.escape(str(coverage.get('coverage')))} · "
            f"IPW recall {html.escape(str(ipw.get('recall')))} "
            f"[{html.escape(str(ipw.get('recall_lower')))}-"
            f"{html.escape(str(ipw.get('recall_upper')))}]</p>"
            if audit
            else "<p>No audit shift selected.</p>"
        )
    )


def render_index(
    cases: list[dict[str, Any]],
    run_id: str,
    gaps: list[dict[str, Any]] | None = None,
    alarms: list[dict[str, Any]] | None = None,
    plans: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
) -> str:
    rows = []
    for case in cases:
        case_id = html.escape(str(case["case_id"]))
        rows.append(
            "<tr>"
            f'<td><a href="/cases/{case_id}">{case_id[:8]}</a></td>'
            f"<td>{html.escape(str(case.get('primary_archetype') or ''))}</td>"
            f"<td>{html.escape(str(case.get('status') or ''))}</td>"
            f"<td>{_badge(bool(case.get('provisional_basis')))}</td>"
            f"<td>{html.escape(str(case.get('created_at') or ''))}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr><th>Case</th><th>Archetype</th><th>Status</th>"
        "<th>Basis</th><th>Created</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        if rows
        else "<p>No cases yet. Run <code>python -m immune.adapters.demo_phase2</code>.</p>"
    )
    gap_rows = "".join(
        f"<li><code>{html.escape(str(gap.get('source_id')))}</code> "
        f"{html.escape(str(gap.get('opened_at')))} → "
        f"{html.escape(str(gap.get('closed_at') or 'open'))}</li>"
        for gap in (gaps or [])
    )
    gap_block = f"<h2>Source gaps</h2><ul>{gap_rows}</ul>" if gap_rows else ""
    alarm_rows = "".join(
        "<tr>"
        f"<td><code>{html.escape(str(alarm.get('family') or ''))}</code></td>"
        f"<td>{html.escape(str(alarm.get('archetype_family') or ''))}</td>"
        f"<td>{html.escape(str(alarm.get('gtin') or ''))}</td>"
        f"<td>{html.escape(str(alarm.get('location_key') or ''))}</td>"
        f"<td>{html.escape(str(alarm.get('calibrated_probability') or '—'))}</td>"
        f"<td>{html.escape(str(alarm.get('context_level') or ''))}</td>"
        "</tr>"
        for alarm in (alarms or [])
    )
    alarm_block = (
        "<h2>Alarms</h2><table><thead><tr><th>Family</th><th>Archetype</th><th>GTIN</th>"
        "<th>Location</th><th>π</th><th>Baseline</th></tr></thead><tbody>"
        + alarm_rows
        + "</tbody></table>"
        if alarm_rows
        else ""
    )
    plan_rows = "".join(
        "<tr>"
        f'<td><a href="/plans/{html.escape(str(plan["plan_id"]))}">'
        f"{html.escape(str(plan['plan_id'])[:8])}</a></td>"
        f"<td>{html.escape(str(plan.get('shift_key') or ''))}</td>"
        f"<td>r{html.escape(str(plan.get('revision') or ''))}</td>"
        f"<td>{len(plan.get('selected', []))}</td>"
        f"<td>{len(plan.get('deferred', []))}</td>"
        f"<td>{html.escape(str(plan.get('plan_hash') or '')[:12])}</td>"
        "</tr>"
        for plan in (plans or [])
    )
    plan_block = (
        "<h2>Shift plans</h2><table><thead><tr><th>Plan</th><th>Shift</th>"
        "<th>Revision</th><th>Selected</th><th>Deferred</th><th>Hash</th></tr></thead>"
        "<tbody>" + plan_rows + "</tbody></table>"
        if plan_rows
        else ""
    )
    approval_rows = "".join(
        "<tr>"
        f'<td><a href="/cases/{html.escape(str(item.get("case_id")))}">'
        f"{html.escape(str(item.get('case_id'))[:8])}</a></td>"
        f"<td>{html.escape(str(item.get('action') or ''))}</td>"
        f"<td>{html.escape(str(item.get('severity') or ''))}</td>"
        f"<td>{html.escape(str(item.get('probability') or ''))}</td>"
        f"<td>{html.escape(str(item.get('benefit_cents') or ''))}</td>"
        f"<td>{html.escape(str(item.get('approval_due_at') or ''))}</td>"
        "</tr>"
        for item in (approvals or [])
    )
    approval_block = (
        "<h2>Pending approvals</h2><table><thead><tr><th>Case</th><th>Action</th>"
        "<th>Severity</th><th>π</th><th>Benefit (cents)</th><th>Due</th></tr></thead>"
        "<tbody>" + approval_rows + "</tbody></table>"
        if approval_rows
        else ""
    )
    return _page(
        "IMMUNE — Case queue",
        f'<p>Run <code>{html.escape(run_id)}</code> · <a href="/learning">Learning</a></p>'
        f"<h2>Case queue</h2>{table}"
        f"{plan_block}{approval_block}{alarm_block}{gap_block}",
    ).decode("utf-8")


def render_plan(plan: dict[str, Any]) -> str:
    def item_rows(items: list[dict[str, Any]]) -> str:
        return "".join(
            "<tr>"
            f"<td>{html.escape(str(item.get('rank') or ''))}</td>"
            f'<td><a href="/cases/{html.escape(str(item.get("case_id")))}">'
            f"{html.escape(str(item.get('case_id'))[:8])}</a></td>"
            f"<td>{html.escape(str(item.get('action') or ''))}</td>"
            f"<td>{html.escape(str(item.get('reason_code') or ''))}</td>"
            f"<td>{html.escape(str(item.get('priority') or ''))}</td>"
            f"<td>{html.escape(str(item.get('minutes') or ''))}</td>"
            f"<td>{html.escape(str(item.get('expires_at') or ''))}</td>"
            "</tr>"
            for item in items
        )

    capacity = plan.get("capacity") or {}
    capacity_rows = "".join(
        f"<li><code>{html.escape(str(key))}</code>: {html.escape(str(value))}</li>"
        for key, value in sorted(capacity.items())
    )
    sections = []
    for label, key in (
        ("Selected", "selected"),
        ("Deferred", "deferred"),
        ("Suppressed", "suppressed"),
    ):
        rows = item_rows(list(plan.get(key, [])))
        sections.append(
            f"<h2>{label}</h2>"
            + (
                "<table><thead><tr><th>Rank</th><th>Case</th><th>Action</th>"
                "<th>Reason</th><th>Priority</th><th>Minutes</th><th>Expires</th>"
                "</tr></thead><tbody>" + rows + "</tbody></table>"
                if rows
                else "<p>None.</p>"
            )
        )
    body = (
        '<p><a href="/">← queue</a></p>'
        f"<h2>Plan {html.escape(str(plan.get('plan_id')))}</h2>"
        f"<p>Shift <code>{html.escape(str(plan.get('shift_key') or ''))}</code> · "
        f"revision {html.escape(str(plan.get('revision') or ''))} · "
        f"policy <code>{html.escape(str(plan.get('policy_version') or ''))}</code></p>"
        f"<p>Plan hash: <code>{html.escape(str(plan.get('plan_hash') or ''))}</code></p>"
        f"<h2>Capacity</h2><ul>{capacity_rows}</ul>" + "".join(sections)
    )
    return _page(f"IMMUNE — plan {plan['plan_id']}", body).decode("utf-8")


def render_case(
    case: dict[str, Any],
    evidence: list[dict[str, Any]],
    tasks: list[dict[str, Any]] | None = None,
) -> str:
    cards = []
    for card in evidence:
        cards.append(
            '<div class="card">'
            f"<strong>Evidence v{int(card['version'])}</strong> "
            f"{_badge(bool(card.get('provisional')))}<br>"
            f"Reason: <code>{html.escape(str(card.get('reason_code') or ''))}</code><br>"
            + (
                f"Detector: <code>{html.escape(str(card['detector'].get('family')))}</code> "
                f"π {html.escape(str(card['detector'].get('calibrated_probability')))} · "
                f"baseline {html.escape(str(card['detector'].get('baseline_context')))} · "
                f"shrinkage {html.escape(str(card['detector'].get('shrinkage')))}<br>"
                if card.get("detector")
                else ""
            )
            + f"State revision: {int(card.get('state_revision', 0))} · "
            f"Aggregate version: {int(card.get('aggregate_version', 0))}<br>"
            f"State hash: <code>{html.escape(str(card.get('state_hash') or ''))}</code><br>"
            f"GTIN {html.escape(str(card.get('gtin') or ''))} at "
            f"{html.escape(str(card.get('location_id') or ''))}, lot "
            f"{html.escape(str(card.get('lot_id') or ''))}, qty "
            f"{html.escape(str(card.get('qty') or ''))}<br>"
            f"Deadline: {html.escape(str(card.get('deadline') or ''))}"
            "</div>"
        )
    body = (
        f'<p><a href="/">← queue</a></p>'
        f"<h2>Case {html.escape(str(case['case_id']))}</h2>"
        f"<p>{_badge(bool(case.get('provisional_basis')))} "
        f'<span class="badge">{html.escape(str(case.get("status") or ""))}</span></p>'
        f"<p>Key: <code>{html.escape(str(case.get('case_key') or ''))}</code><br>"
        f"Archetype: {html.escape(str(case.get('primary_archetype') or ''))}<br>"
        f"First seen: {html.escape(str(case.get('first_seen') or ''))} · "
        f"Last seen: {html.escape(str(case.get('last_seen') or ''))}<br>"
        f"Finalized: {html.escape(str(case.get('finalized_at') or 'not yet'))} · "
        f"Canonical revision: {html.escape(str(case.get('canonical_state_revision') or '—'))}</p>"
        f"<p>Severity: {html.escape(str(case.get('severity') or '—'))} · "
        f"priority: {html.escape(str(case.get('priority') or '—'))} · "
        f"action: {html.escape(str(case.get('action') or '—'))} · "
        f"mode: {html.escape(str(case.get('execution_mode') or '—'))}<br>"
        f"Approval: {html.escape(str(case.get('approval_ref') or '—'))} · "
        f"role: {html.escape(str(case.get('approver_role') or '—'))} · "
        f"due: {html.escape(str(case.get('approval_due_at') or '—'))}</p>"
        + (
            '<div class="card"><strong>Reconciliation required</strong><br>'
            "A completed control action was followed by a correction; review the "
            "reconciliation record.</div>"
            if case.get("reconciliation_required")
            else ""
        )
        + "<h2>Action tasks</h2>"
        + (
            "<ul>"
            + "".join(
                f"<li><code>{html.escape(str(task.get('action') or ''))}</code> "
                f"{html.escape(str(task.get('assigned_role') or ''))} · "
                f"{html.escape(str(task.get('status') or ''))} · "
                f"due {html.escape(str(task.get('due_at') or ''))}</li>"
                for task in (tasks or [])
            )
            + "</ul>"
            if tasks
            else "<p>No action tasks.</p>"
        )
        + "<h2>Evidence</h2>"
        + ("".join(cards) or "<p>No evidence yet.</p>")
    )
    return _page(f"IMMUNE — {case['case_id']}", body).decode("utf-8")


def _not_found(message: str) -> bytes:
    return _page("IMMUNE — not found", f'<div class="error">{html.escape(message)}</div>')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/healthz":
            body = b'{"status":"ok","service":"immune-ui"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif path.startswith("/cases/"):
            case_id = path.rsplit("/", 1)[-1]
            try:
                case = _fetch_json(f"/v1/cases/{case_id}")
                evidence = _fetch_json(f"/v1/cases/{case_id}/evidence")
                try:
                    tasks = _fetch_json(f"/v1/cases/{case_id}/tasks").get("items", [])
                except (HTTPError, URLError):
                    tasks = []
                body = render_case(case, evidence.get("items", []), tasks).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except HTTPError as exc:
                body = _not_found(f"Case unavailable ({exc.code}).")
                self.send_response(exc.code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except URLError:
                body = _not_found("The Query API is unavailable.")
                self.send_response(503)
                self.send_header("Content-Type", "text/html; charset=utf-8")
        elif path.startswith("/plans/"):
            plan_id = path.rsplit("/", 1)[-1]
            try:
                plan = _fetch_json(f"/v1/plans/{plan_id}")
                body = render_plan(plan).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except HTTPError as exc:
                body = _not_found(f"Plan unavailable ({exc.code}).")
                self.send_response(exc.code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except URLError:
                body = _not_found("The Query API is unavailable.")
                self.send_response(503)
                self.send_header("Content-Type", "text/html; charset=utf-8")
        elif path == "/learning":
            try:
                report = _fetch_json(f"/v1/runs/{RUN_ID}/learning/report")
                body = render_learning(report).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except (HTTPError, URLError):
                body = _not_found("The learning read model is unavailable.")
                self.send_response(503)
                self.send_header("Content-Type", "text/html; charset=utf-8")
        elif path == "/":
            try:
                payload = _fetch_json(f"/v1/cases?run_id={RUN_ID}")
                try:
                    watermarks = _fetch_json(f"/v1/runs/{RUN_ID}/watermarks")
                    gaps = list(watermarks.get("gaps", []))
                except (HTTPError, URLError):
                    gaps = []
                try:
                    alarm_payload = _fetch_json(f"/v1/runs/{RUN_ID}/alarms?limit=100")
                    alarms = list(alarm_payload.get("items", []))
                except (HTTPError, URLError):
                    alarms = []
                try:
                    plan_payload = _fetch_json(f"/v1/plans?run_id={RUN_ID}")
                    plans = list(plan_payload.get("items", []))
                except (HTTPError, URLError):
                    plans = []
                try:
                    approval_payload = _fetch_json(f"/v1/runs/{RUN_ID}/approvals")
                    approvals = list(approval_payload.get("items", []))
                except (HTTPError, URLError):
                    approvals = []
                body = render_index(
                    payload.get("items", []), RUN_ID, gaps, alarms, plans, approvals
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            except (HTTPError, URLError):
                body = _not_found("The Query API is unavailable.")
                self.send_response(503)
                self.send_header("Content-Type", "text/html; charset=utf-8")
        else:
            body = _not_found("Not found.")
            self.send_response(404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(os.getenv("IMMUNE_UI_PORT", "8501"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
