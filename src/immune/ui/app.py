"""Server-rendered operator console (Phase 8, ADR-0031).

The console is dependency-free and API-only. It imports the standard library and its own
modules; it never imports the domain, application or adapter packages. Pages are semantic
HTML with no JavaScript, no external fonts or CDNs and no raw payloads or approver identity.

Read pages cover the queue, case detail, plan detail, learning/fitness, audit and the scenario
control page. Scenario mutations are proxied server-side with a CSRF token and the demo admin
role; in pilot mode the demo routes are absent and the page returns 404.
"""

from __future__ import annotations

import contextlib
import hashlib
import html
import json
import os
import secrets
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen

QUERY_URL = os.getenv("IMMUNE_QUERY_URL", "http://127.0.0.1:8000")
DEFAULT_RUN_ID = os.getenv("IMMUNE_RUN_ID", "demo-7day-a")
CSRF_SECRET = os.getenv("IMMUNE_UI_CSRF_SECRET") or secrets.token_hex(32)
DEMO_MODE = os.getenv("IMMUNE_ENV", "demo") == "demo"
PAGE_SIZE = 20

#: Every Query/demo call the UI makes. The contract test checks each path and method against
#: the committed OpenAPI documents.
API_CALLS: tuple[tuple[str, str], ...] = (
    ("GET", "/v1/cases"),
    ("GET", "/v1/cases/{case_id}"),
    ("GET", "/v1/cases/{case_id}/evidence"),
    ("GET", "/v1/cases/{case_id}/tasks"),
    ("GET", "/v1/plans"),
    ("GET", "/v1/plans/{plan_id}"),
    ("GET", "/v1/runs/{run_id}/approvals"),
    ("GET", "/v1/runs/{run_id}/alarms"),
    ("GET", "/v1/runs/{run_id}/watermarks"),
    ("GET", "/v1/runs/{run_id}/metrics"),
    ("GET", "/v1/runs/{run_id}/audit"),
    ("GET", "/v1/runs/{run_id}/audit/verify"),
    ("GET", "/v1/runs/{run_id}/learning/report"),
    ("GET", "/v1/demo/scenarios"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/start"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/pause"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/resume"),
    ("POST", "/v1/demo/scenarios/{scenario_id}/reset"),
)

#: Fields the UI reads from named Query schemas. The contract test fails if a field disappears.
SCHEMA_FIELDS: dict[str, tuple[str, ...]] = {
    "CaseSummary": (
        "case_id",
        "status",
        "primary_archetype",
        "provisional_basis",
        "created_at",
        "severity",
        "priority",
        "action",
        "execution_mode",
        "approval_due_at",
    ),
    "CaseDetail": (
        "case_key",
        "first_seen",
        "last_seen",
        "finalized_at",
        "canonical_state_revision",
        "approval_ref",
        "approver_role",
        "reconciliation_required",
        "last_plan_id",
        "suppression_reason",
    ),
    "EvidenceItem": (
        "version",
        "reason_code",
        "state_revision",
        "aggregate_version",
        "state_hash",
        "gtin",
        "location_id",
        "lot_id",
        "qty",
        "deadline",
        "provisional",
        "detector",
    ),
    "ActionPlan": (
        "plan_id",
        "shift_key",
        "revision",
        "previous_plan_id",
        "policy_version",
        "policy_hash",
        "plan_hash",
        "capacity",
        "capacity_minutes",
        "selected",
        "deferred",
        "suppressed",
    ),
    "PlanItem": (
        "case_id",
        "rank",
        "priority",
        "benefit_cents",
        "adjusted_benefit_cents",
        "minutes",
        "action",
        "reason_code",
        "capacity_overrun",
        "near_tie",
        "expires_at",
    ),
    "ApprovalQueueItem": (
        "approval_id",
        "case_id",
        "case_key",
        "plan_id",
        "action",
        "severity",
        "priority",
        "probability",
        "benefit_cents",
        "approval_due_at",
        "approved_by_role",
    ),
    "AlarmItem": (
        "family",
        "archetype_family",
        "gtin",
        "location_key",
        "calibrated_probability",
        "state_revision",
        "raised_at",
        "provisional",
    ),
    "LearningReport": (
        "mode",
        "policy_version",
        "config_hash",
        "fitness",
        "memory",
        "checkpoints",
        "censoring",
    ),
    "AuditVerification": (
        "audit_chain_ok",
        "audit_anchor_ok",
        "anchor_status",
        "head_hash",
        "latest_anchor",
    ),
}

STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
background:#0b1120;color:#e2e8f0;margin:0;padding:0;line-height:1.5}
header{background:#0f172a;border-bottom:1px solid #1e293b}
nav{max-width:78rem;margin:0 auto;padding:.9rem 1.25rem;display:flex;gap:1rem;flex-wrap:wrap;
align-items:center}
nav strong{color:#f8fafc;margin-right:.5rem}
main{max-width:78rem;margin:0 auto;padding:1.5rem 1.25rem 4rem}
h1{font-size:1.5rem;margin:.25rem 0 .5rem}
h2{font-size:1.1rem;margin:1.75rem 0 .5rem;color:#cbd5e1}
h3{font-size:.95rem;margin:1rem 0 .35rem;color:#cbd5e1}
a{color:#7dd3fc;text-decoration:none}
a:hover,a:focus{text-decoration:underline}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{
outline:3px solid #38bdf8;outline-offset:2px}
table{width:100%;border-collapse:collapse;background:#0f172a;border:1px solid #1e293b}
th,td{padding:.55rem .7rem;text-align:left;border-bottom:1px solid #1e293b;font-size:.88rem;
vertical-align:top}
th{color:#94a3b8;font-weight:600}
.card{background:#0f172a;border:1px solid #1e293b;border-radius:10px;padding:1rem;margin:.75rem 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:.75rem}
.badge{display:inline-block;padding:.1rem .5rem;border-radius:999px;font-size:.75rem;
border:1px solid #334155;color:#cbd5e1}
.provisional{background:#422006;border-color:#a16207;color:#fde68a}
.final{background:#052e16;border-color:#166534;color:#bbf7d0}
.incident{background:#450a0a;border-color:#991b1b;color:#fecaca;padding:1rem;border-radius:8px;
border:1px solid #991b1b;margin:1rem 0}
.notice{background:#082f49;border-color:#075985;color:#bae6fd;padding:.8rem 1rem;
border-radius:8px;margin:1rem 0}
.error{background:#450a0a;border-color:#991b1b;color:#fecaca;padding:1rem;border-radius:8px}
.muted{color:#94a3b8}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.25rem 1rem;margin:.5rem 0}
dt{color:#94a3b8}
dd{margin:0}
code{color:#7dd3fc;overflow-wrap:anywhere}
form.inline{display:inline}
input,select,button{font:inherit;color:#e2e8f0;background:#0f172a;border:1px solid #334155;
border-radius:6px;padding:.35rem .5rem}
button{background:#0369a1;border-color:#0284c7;cursor:pointer}
button:hover{background:#0284c7}
ul.plain{list-style:none;padding:0;margin:0}
ul.plain li{padding:.3rem 0;border-bottom:1px solid #1e293b}
.skip{position:absolute;left:-9999px}
.skip:focus{left:1rem;top:1rem;background:#0f172a;padding:.5rem;z-index:10}
"""


class ApiUnavailable(Exception):
    pass


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _badge(provisional: bool) -> str:
    if provisional:
        return '<span class="badge provisional">provisional</span>'
    return '<span class="badge final">final</span>'


def _nav(active: str, run_id: str) -> str:
    items = [
        ("/", "Cases", "cases"),
        ("/learning", "Learning", "learning"),
        ("/audit", "Audit", "audit"),
    ]
    if DEMO_MODE:
        items.append(("/scenarios", "Scenarios", "scenarios"))
    links = "".join(
        f'<a href="{href}"{' aria-current="page"' if key == active else ""}>{label}</a>'
        for href, label, key in items
    )
    return (
        '<header><nav aria-label="Primary">'
        f"<strong>IMMUNE</strong>{links}"
        f'<span class="muted">run <code>{_esc(run_id)}</code></span>'
        "</nav></header>"
    )


def _page(title: str, body: str, *, run_id: str = DEFAULT_RUN_ID, active: str = "") -> bytes:
    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_esc(title)} — IMMUNE</title><style>{STYLE}</style></head><body>"
        '<a class="skip" href="#main">Skip to content</a>'
        f'{_nav(active, run_id)}<main id="main">{body}</main></body></html>'
    ).encode()


def _format_time(value: object) -> str:
    if not value:
        return "—"
    return _esc(value)


def _age(value: object) -> str:
    if not isinstance(value, str):
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return "—"
    now = datetime.now(tz=UTC)
    seconds = max(0, int((now - parsed).total_seconds()))
    if seconds < 3600:
        return f"{seconds // 60} min"
    if seconds < 86_400:
        return f"{seconds // 3600} h"
    return f"{seconds // 86_400} d"


class QueryClient:
    """The only way the UI reaches the system: the versioned Query/demo API."""

    def __init__(
        self,
        base_url: str = QUERY_URL,
        *,
        role: str = "viewer",
        timeout: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.role = role
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        role: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urlencode(
                {key: value for key, value in params.items() if value is not None}
            )
        payload = None
        request_headers = {"Accept": "application/json"}
        if method != "GET":
            payload = json.dumps(body or {}, sort_keys=True).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if (role or self.role) != "none":
            request_headers["X-Immune-Demo-Role"] = role or self.role
        token = os.getenv("IMMUNE_QUERY_TOKEN")
        token_file = os.getenv("IMMUNE_QUERY_TOKEN_FILE")
        if not token and token_file:
            try:
                token = Path(token_file).read_text(encoding="utf-8").strip()
            except OSError:
                token = None
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
            request_headers.pop("X-Immune-Demo-Role", None)
        if headers:
            request_headers.update(headers)
        request = Request(url, data=payload, method=method, headers=request_headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            try:
                problem = json.loads(exc.read().decode("utf-8") or "{}")
            except ValueError:
                problem = {}
            raise ApiError(
                exc.code,
                str(problem.get("code") or "HTTP_ERROR"),
                str(problem.get("detail") or "The request failed."),
            ) from exc
        except (URLError, TimeoutError, ConnectionError) as exc:
            raise ApiUnavailable("The Query API is unavailable.") from exc

    def get(self, path: str, **params: Any) -> Any:
        return self.request("GET", path, params=params)

    def cases(
        self,
        run_id: str,
        *,
        status: str | None = None,
        archetype_family: str | None = None,
        cursor: str | None = None,
        limit: int = PAGE_SIZE,
    ) -> dict[str, Any]:
        return self.request(
            "GET",
            "/v1/cases",
            params={
                "run_id": run_id,
                "status": status,
                "archetype_family": archetype_family,
                "cursor": cursor,
                "limit": limit,
            },
        )

    def case(self, case_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/cases/{quote(case_id, safe='')}")

    def evidence(self, case_id: str) -> dict[str, Any]:
        return self.request(
            "GET", f"/v1/cases/{quote(case_id, safe='')}/evidence", params={"limit": 100}
        )

    def tasks(self, case_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/cases/{quote(case_id, safe='')}/tasks")

    def plans(self, run_id: str, *, limit: int = PAGE_SIZE) -> dict[str, Any]:
        return self.request("GET", "/v1/plans", params={"run_id": run_id, "limit": limit})

    def plan(self, plan_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/plans/{quote(plan_id, safe='')}")

    def approvals(self, run_id: str) -> dict[str, Any]:
        return self.request(
            "GET", f"/v1/runs/{quote(run_id, safe='')}/approvals", params={"limit": 100}
        )

    def alarms(self, run_id: str) -> dict[str, Any]:
        return self.request(
            "GET", f"/v1/runs/{quote(run_id, safe='')}/alarms", params={"limit": 100}
        )

    def watermarks(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/runs/{quote(run_id, safe='')}/watermarks")

    def metrics(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/runs/{quote(run_id, safe='')}/metrics")

    def audit(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/runs/{quote(run_id, safe='')}/audit", params={"limit": 50})

    def audit_verify(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/runs/{quote(run_id, safe='')}/audit/verify")

    def learning(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/v1/runs/{quote(run_id, safe='')}/learning/report")

    def scenarios(self) -> dict[str, Any]:
        return self.request("GET", "/v1/demo/scenarios", role="admin")

    def scenario_action(
        self, scenario_id: str, operation: str, *, idempotency_key: str
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if operation in {"start", "reset"}:
            body = {"speed": 2016.0}
        return self.request(
            "POST",
            f"/v1/demo/scenarios/{quote(scenario_id, safe='')}/{operation}",
            body=body,
            role="admin",
            headers={"Idempotency-Key": idempotency_key},
        )


def render_index(
    cases: list[dict[str, Any]],
    run_id: str,
    gaps: list[dict[str, Any]] | None = None,
    alarms: list[dict[str, Any]] | None = None,
    plans: list[dict[str, Any]] | None = None,
    approvals: list[dict[str, Any]] | None = None,
    *,
    next_cursor: str | None = None,
    status: str | None = None,
    archetype_family: str | None = None,
    api_error: str | None = None,
) -> str:
    rows = []
    for case in cases:
        case_id = _esc(case.get("case_id"))
        rows.append(
            "<tr>"
            f'<td><a href="/cases/{case_id}">{_esc(str(case.get("case_id") or "")[:8])}</a></td>'
            f"<td>{_esc(case.get('primary_archetype'))}</td>"
            f"<td>{_esc(case.get('status'))}</td>"
            f"<td>{_badge(bool(case.get('provisional_basis')))}</td>"
            f"<td>{_esc(case.get('severity'))}</td>"
            f"<td>{_esc(case.get('priority'))}</td>"
            f"<td>{_esc(case.get('action'))}</td>"
            f"<td>{_age(case.get('created_at'))}</td>"
            f"<td>{_format_time(case.get('approval_due_at'))}</td>"
            "</tr>"
        )
    table = (
        '<table><caption class="muted">Case queue</caption><thead><tr><th>Case</th>'
        "<th>Archetype</th><th>Status</th><th>Basis</th><th>Severity</th><th>Priority</th>"
        "<th>Action</th><th>Age</th><th>Approval due</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
        if rows
        else '<div class="notice">No cases yet. Start the demo scenario from '
        '<a href="/scenarios">Scenarios</a>, or wait for the worker to process events.</div>'
    )
    filter_form = (
        '<form method="get" action="/" class="card" aria-label="Queue filters">'
        f'<input type="hidden" name="run_id" value="{_esc(run_id)}">'
        '<label>Status <select name="status">'
        '<option value="">any</option>'
        + "".join(
            f'<option value="{value}"{" selected" if status == value else ""}>{value}</option>'
            for value in (
                "OPEN",
                "TRIAGED",
                "AWAITING_APPROVAL",
                "ACTIONED",
                "CLOSED_CONFIRMED",
                "CLOSED_REJECTED",
                "SUPERSEDED",
                "EXPIRED",
            )
        )
        + "</select></label> "
        f'<label>Archetype <input name="archetype_family" value="{_esc(archetype_family)}" '
        'size="18"></label> <button type="submit">Filter</button> '
        f'<a href="/?run_id={_esc(run_id)}">Clear</a></form>'
    )
    pager = ""
    if next_cursor:
        query = urlencode(
            {
                "run_id": run_id,
                "status": status or "",
                "archetype_family": archetype_family or "",
                "cursor": next_cursor,
            }
        )
        pager = f'<p><a href="/?{query}">Next page →</a></p>'
    gap_rows = "".join(
        f"<li><code>{_esc(gap.get('source_id'))}</code> {_esc(gap.get('opened_at'))} → "
        f"{_esc(gap.get('closed_at') or 'open')}</li>"
        for gap in (gaps or [])
    )
    gap_block = f'<h2>Source gaps</h2><ul class="plain">{gap_rows}</ul>' if gap_rows else ""
    alarm_rows = "".join(
        "<tr>"
        f"<td>{_esc(alarm.get('family'))}</td><td>{_esc(alarm.get('archetype_family'))}</td>"
        f"<td>{_esc(alarm.get('gtin'))}</td><td>{_esc(alarm.get('location_key'))}</td>"
        f"<td>{_esc(alarm.get('calibrated_probability'))}</td>"
        f"<td>{_esc(alarm.get('state_revision'))}</td>"
        f"<td>{_format_time(alarm.get('raised_at'))}</td></tr>"
        for alarm in (alarms or [])
    )
    alarm_block = (
        "<h2>Alarms</h2><table><thead><tr><th>Family</th><th>Archetype</th><th>GTIN</th>"
        "<th>Location</th><th>π</th><th>Revision</th><th>Raised</th></tr></thead><tbody>"
        + alarm_rows
        + "</tbody></table>"
        if alarm_rows
        else ""
    )
    plan_rows = "".join(
        "<tr>"
        f'<td><a href="/plans/{_esc(plan.get("plan_id"))}">'
        f"{_esc(str(plan.get('plan_id') or '')[:8])}</a></td>"
        f"<td>{_esc(plan.get('shift_key'))}</td><td>r{_esc(plan.get('revision'))}</td>"
        f"<td>{len(plan.get('selected') or [])}</td>"
        f"<td>{len(plan.get('deferred') or [])}</td>"
        f"<td>{len(plan.get('suppressed') or [])}</td>"
        f"<td><code>{_esc(str(plan.get('plan_hash') or '')[:12])}</code></td></tr>"
        for plan in (plans or [])
    )
    plan_block = (
        "<h2>Shift plans</h2><table><thead><tr><th>Plan</th><th>Shift</th><th>Revision</th>"
        "<th>Selected</th><th>Deferred</th><th>Suppressed</th><th>Hash</th></tr></thead>"
        "<tbody>" + plan_rows + "</tbody></table>"
        if plan_rows
        else ""
    )
    approval_rows = "".join(
        "<tr>"
        f'<td><a href="/cases/{_esc(item.get("case_id"))}">'
        f"{_esc(str(item.get('case_id') or '')[:8])}</a></td>"
        f"<td>{_esc(item.get('action'))}</td><td>{_esc(item.get('severity'))}</td>"
        f"<td>{_esc(item.get('probability'))}</td><td>{_esc(item.get('benefit_cents'))}</td>"
        f"<td>{_format_time(item.get('approval_due_at'))}</td></tr>"
        for item in (approvals or [])
    )
    approval_block = (
        "<h2>Pending approvals</h2><table><thead><tr><th>Case</th><th>Action</th>"
        "<th>Severity</th><th>π</th><th>Benefit (cents)</th><th>Due</th></tr></thead>"
        "<tbody>" + approval_rows + "</tbody></table>"
        if approval_rows
        else ""
    )
    error_block = f'<div class="error" role="alert">{_esc(api_error)}</div>' if api_error else ""
    body = (
        f"{error_block}"
        f'<p class="muted">Run <a href="/?run_id={_esc(run_id)}"><code>{_esc(run_id)}</code></a>'
        " · read-only console; stock-changing decisions remain API/CLI actions.</p>"
        f"{filter_form}<h2>Case queue</h2>{table}{pager}{plan_block}{approval_block}"
        f"{alarm_block}{gap_block}"
    )
    return _page("Case queue", body, run_id=run_id, active="cases").decode("utf-8")


def render_case(
    case: dict[str, Any],
    evidence: list[dict[str, Any]],
    tasks: list[dict[str, Any]] | None = None,
    *,
    plan: dict[str, Any] | None = None,
    audit: list[dict[str, Any]] | None = None,
    run_id: str | None = None,
) -> str:
    cards = []
    for card in evidence:
        detector = card.get("detector") or {}
        detector_block = ""
        if detector:
            detector_block = (
                "<dl>"
                f"<dt>Detector</dt><dd><code>{_esc(detector.get('family'))}</code></dd>"
                f"<dt>π</dt><dd>{_esc(detector.get('calibrated_probability'))}</dd>"
                f"<dt>Baseline</dt><dd>{_esc(detector.get('baseline_context'))}</dd>"
                f"<dt>Shrinkage</dt><dd>{_esc(detector.get('shrinkage'))}</dd>"
                f"<dt>Effective sample</dt><dd>{_esc(detector.get('effective_sample'))}</dd>"
                "</dl>"
            )
        cards.append(
            '<div class="card">'
            f"<strong>Evidence v{_esc(card.get('version'))}</strong> "
            f"{_badge(bool(card.get('provisional')))}"
            f"<dl><dt>Reason</dt><dd><code>{_esc(card.get('reason_code'))}</code></dd>"
            f"<dt>State revision</dt><dd>{_esc(card.get('state_revision'))}</dd>"
            f"<dt>Aggregate version</dt><dd>{_esc(card.get('aggregate_version'))}</dd>"
            f"<dt>State hash</dt><dd><code>{_esc(card.get('state_hash'))}</code></dd>"
            f"<dt>GTIN</dt><dd>{_esc(card.get('gtin'))}</dd>"
            f"<dt>Location</dt><dd>{_esc(card.get('location_id'))}</dd>"
            f"<dt>Lot</dt><dd>{_esc(card.get('lot_id'))}</dd>"
            f"<dt>Quantity</dt><dd>{_esc(card.get('qty'))}</dd>"
            f"<dt>Deadline</dt><dd>{_format_time(card.get('deadline'))}</dd></dl>"
            f"{detector_block}</div>"
        )
    task_items = "".join(
        f"<li><code>{_esc(task.get('action'))}</code> {_esc(task.get('assigned_role'))} · "
        f"{_esc(task.get('status'))} · due {_format_time(task.get('due_at'))}</li>"
        for task in (tasks or [])
    )
    task_block = f'<ul class="plain">{task_items}</ul>' if task_items else "<p>No action tasks.</p>"
    audit_rows = "".join(
        "<tr>"
        f"<td>{_esc(entry.get('seq'))}</td><td>{_esc(entry.get('event_type'))}</td>"
        f"<td>{_esc(entry.get('actor_role'))}</td>"
        f"<td>{_format_time(entry.get('occurred_at'))}</td></tr>"
        for entry in (audit or [])
    )
    plan_block = (
        f'<p>Linked plan: <a href="/plans/{_esc(plan.get("plan_id"))}">'
        f"{_esc(str(plan.get('plan_id') or '')[:8])}</a> · revision "
        f"{_esc(plan.get('revision'))} · hash "
        f"<code>{_esc(str(plan.get('plan_hash') or '')[:16])}</code></p>"
        if plan
        else "<p>No linked plan yet.</p>"
    )
    body = (
        f'<p><a href="/">← queue</a></p>'
        f"<h1>Case {_esc(case.get('case_id'))}</h1>"
        f"<p>{_badge(bool(case.get('provisional_basis')))} "
        f'<span class="badge">{_esc(case.get("status"))}</span></p>'
        '<div class="grid"><div class="card"><h3>Identity</h3><dl>'
        f"<dt>Case key</dt><dd><code>{_esc(case.get('case_key'))}</code></dd>"
        f"<dt>Archetype</dt><dd>{_esc(case.get('primary_archetype'))}</dd>"
        f"<dt>Created</dt><dd>{_format_time(case.get('created_at'))}</dd>"
        f"<dt>First seen</dt><dd>{_format_time(case.get('first_seen'))}</dd>"
        f"<dt>Last seen</dt><dd>{_format_time(case.get('last_seen'))}</dd>"
        f"<dt>Finalized</dt><dd>{_format_time(case.get('finalized_at'))}</dd>"
        f"<dt>Canonical revision</dt><dd>{_esc(case.get('canonical_state_revision'))}</dd>"
        '</dl></div><div class="card"><h3>Decision</h3><dl>'
        f"<dt>Severity</dt><dd>{_esc(case.get('severity'))}</dd>"
        f"<dt>Priority</dt><dd>{_esc(case.get('priority'))}</dd>"
        f"<dt>Action</dt><dd>{_esc(case.get('action'))}</dd>"
        f"<dt>Execution mode</dt><dd>{_esc(case.get('execution_mode'))}</dd>"
        f"<dt>Approval reference</dt><dd>{_esc(case.get('approval_ref'))}</dd>"
        f"<dt>Approver role</dt><dd>{_esc(case.get('approver_role'))}</dd>"
        f"<dt>Approval due</dt><dd>{_format_time(case.get('approval_due_at'))}</dd>"
        "</dl></div></div>"
        + (
            '<div class="incident" role="alert"><strong>Reconciliation required.</strong> '
            "A completed control action was followed by a correction; review the "
            "reconciliation record.</div>"
            if case.get("reconciliation_required")
            else ""
        )
        + plan_block
        + f"<h2>Action tasks</h2>{task_block}"
        + f"<h2>Evidence</h2>{''.join(cards) or '<p>No evidence yet.</p>'}"
        + (
            "<h2>Recent audit entries</h2><table><thead><tr><th>Seq</th><th>Event</th>"
            "<th>Role</th><th>Occurred</th></tr></thead><tbody>" + audit_rows + "</tbody></table>"
            if audit_rows
            else ""
        )
    )
    return _page(
        f"Case {case.get('case_id')}",
        body,
        run_id=run_id or str(case.get("run_id") or DEFAULT_RUN_ID),
        active="cases",
    ).decode("utf-8")


def _item_table(items: list[dict[str, Any]], label: str) -> str:
    rows = "".join(
        "<tr>"
        f'<td><a href="/cases/{_esc(item.get("case_id"))}">'
        f"{_esc(str(item.get('case_id') or '')[:8])}</a></td>"
        f"<td>{_esc(item.get('rank'))}</td><td>{_esc(item.get('action'))}</td>"
        f"<td>{_esc(item.get('reason_code'))}</td><td>{_esc(item.get('priority'))}</td>"
        f"<td>{_esc(item.get('minutes'))}</td>"
        f"<td>{_esc(item.get('benefit_cents'))}</td>"
        f"<td>{_esc(item.get('adjusted_benefit_cents'))}</td>"
        f"<td>{'yes' if item.get('capacity_overrun') else 'no'}</td>"
        f"<td>{'yes' if item.get('near_tie') else 'no'}</td>"
        f"<td>{_format_time(item.get('expires_at'))}</td></tr>"
        for item in items
    )
    return f"<h2>{label}</h2>" + (
        "<table><thead><tr><th>Case</th><th>Rank</th><th>Action</th><th>Reason</th>"
        "<th>Priority</th><th>Minutes</th><th>Benefit</th><th>Adjusted</th>"
        "<th>Overrun</th><th>Near tie</th><th>Expires</th></tr></thead><tbody>"
        + rows
        + "</tbody></table>"
        if rows
        else "<p>None.</p>"
    )


def render_plan(plan: dict[str, Any], *, run_id: str | None = None) -> str:
    capacity = plan.get("capacity") or {}
    capacity_rows = "".join(
        f"<dt><code>{_esc(key)}</code></dt><dd>{_esc(value)}</dd>"
        for key, value in sorted(capacity.items())
    )
    previous = (
        f'<p>Previous revision: <a href="/plans/{_esc(plan.get("previous_plan_id"))}">'
        f"{_esc(str(plan.get('previous_plan_id'))[:8])}</a></p>"
        if plan.get("previous_plan_id")
        else "<p>First revision.</p>"
    )
    body = (
        '<p><a href="/">← queue</a></p>'
        f"<h1>Plan {_esc(plan.get('plan_id'))}</h1>"
        f"<p>Shift <code>{_esc(plan.get('shift_key'))}</code> · revision "
        f"{_esc(plan.get('revision'))} · policy "
        f"<code>{_esc(plan.get('policy_version'))}</code></p>"
        f"<p>Plan hash: <code>{_esc(plan.get('plan_hash'))}</code><br>"
        f"Policy hash: <code>{_esc(plan.get('policy_hash'))}</code></p>"
        + previous
        + f"<h2>Capacity math</h2><dl>{capacity_rows}</dl>"
        f"<p>Controller capacity: {_esc(plan.get('capacity_minutes'))} minutes.</p>"
        f'<p class="muted">Old plans are immutable; a revision links to its predecessor.</p>'
        + _item_table(list(plan.get("selected") or []), "Selected")
        + _item_table(list(plan.get("deferred") or []), "Deferred")
        + _item_table(list(plan.get("suppressed") or []), "Suppressed")
    )
    return _page(
        f"Plan {plan.get('plan_id')}",
        body,
        run_id=run_id or str(plan.get("run_id") or DEFAULT_RUN_ID),
        active="cases",
    ).decode("utf-8")


def render_learning(report: dict[str, Any], *, run_id: str | None = None) -> str:
    mode = _esc(report.get("mode") or "frozen")
    mode_class = "final" if mode == "learning" else "provisional"
    fitness_rows = "".join(
        "<tr>"
        f"<td><code>{_esc(row.get('family'))}</code></td>"
        f"<td><code>{_esc(str(row.get('artifact_id') or '')[:12])}</code></td>"
        f"<td>{_esc(row.get('tp') or 0)}</td><td>{_esc(row.get('fp') or 0)}</td>"
        f"<td>{_esc(row.get('excluded') or 0)}</td>"
        f"<td>{_esc(row.get('fitness'))}</td><td>{_esc(row.get('cost_fitness'))}</td></tr>"
        for row in report.get("fitness", [])
    )
    fitness = (
        "<h2>Fitness</h2><table><thead><tr><th>Family</th><th>Artifact</th><th>TP</th>"
        "<th>FP</th><th>Excluded</th><th>Count fitness</th><th>Cost fitness</th></tr></thead>"
        "<tbody>" + fitness_rows + "</tbody></table>"
        if fitness_rows
        else "<h2>Fitness</h2><p>No labels applied yet. The plumbing is visible; this is not a "
        "learning-lift claim.</p>"
    )
    memory_rows = "".join(
        "<tr>"
        f"<td><code>{_esc(row.get('archetype_family'))}</code></td>"
        f"<td>{_esc(row.get('detector_family'))}</td><td>{_esc(row.get('zone_key'))}</td>"
        f"<td>{_esc(row.get('hit_count') or 0)}</td>"
        f"<td>{_esc(row.get('severity_uplift'))}</td>"
        f"<td>{_esc(row.get('prefill_action') or '—')}</td></tr>"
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
        f"<td><code>{_esc(str(row.get('checkpoint_id') or '')[:8])}</code></td>"
        f"<td>{_esc(row.get('simulated_day'))}</td><td>{_esc(row.get('status'))}</td>"
        f"<td>{_esc(row.get('candidates_evaluated') or 0)}</td>"
        f"<td>{_esc((row.get('summary') or {}).get('promoted') or [])}</td></tr>"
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
    body = (
        '<p><a href="/">← cases</a></p>'
        f"<h1>Learning and fitness</h1>"
        f'<p><span class="badge {mode_class}">mode: {mode}</span> '
        '<span class="badge provisional">exploratory</span></p>'
        "<dl><dt>Policy</dt>"
        f"<dd><code>{_esc(report.get('policy_version'))}</code></dd>"
        "<dt>Config hash</dt>"
        f"<dd><code>{_esc(str(report.get('config_hash') or '')[:16])}</code></dd></dl>"
        '<div class="notice">The learning holdout remains sealed. Learning-on and frozen arms '
        "were identical by construction in Phase 6/7; this panel shows plumbing, not lift."
        "</div>" + fitness + memory + checkpoints + "<h2>Labels and censoring</h2>"
        f"<p>Open cases: {_esc(censoring.get('open_cases', 0))} · censored: "
        f"{_esc(censoring.get('censored', 0))} · labelled credits: "
        f"{_esc(censoring.get('labelled', 0))}</p>"
        + "<h2>Random audits</h2>"
        + (
            f"<p>Planned {_esc(coverage.get('planned', 0))} · completed "
            f"{_esc(coverage.get('completed', 0))} · coverage {_esc(coverage.get('coverage'))} · "
            f"IPW recall {_esc(ipw.get('recall'))} "
            f"[{_esc(ipw.get('recall_lower'))}-{_esc(ipw.get('recall_upper'))}]</p>"
            if audit
            else "<p>No audit shift selected.</p>"
        )
    )
    return _page(
        "Learning",
        body,
        run_id=run_id or str(report.get("run_id") or DEFAULT_RUN_ID),
        active="learning",
    ).decode("utf-8")


def render_audit(
    verification: dict[str, Any],
    entries: list[dict[str, Any]],
    *,
    metrics: dict[str, Any] | None = None,
    run_id: str = DEFAULT_RUN_ID,
) -> str:
    chain_ok = bool(verification.get("audit_chain_ok"))
    anchor_ok = verification.get("audit_anchor_ok")
    incident = ""
    if not chain_ok:
        incident = (
            '<div class="incident" role="alert"><strong>Incident: audit chain broken.</strong> '
            "Stop and follow the audit-chain runbook before serving more decisions.</div>"
        )
    elif anchor_ok is False:
        incident = (
            '<div class="incident" role="alert"><strong>Incident: audit anchor mismatch.</strong> '
            "The latest anchor does not match the recomputed head.</div>"
        )
    elif anchor_ok is None:
        incident = (
            '<div class="notice">No audit anchor exists yet. Anchoring is pending; this is not '
            "a chain failure.</div>"
        )
    latest = verification.get("latest_anchor") or {}
    rows = "".join(
        "<tr>"
        f"<td>{_esc(entry.get('seq'))}</td><td>{_esc(entry.get('event_type'))}</td>"
        f"<td>{_esc(entry.get('actor_role'))}</td>"
        f"<td><code>{_esc(str(entry.get('entry_hash') or '')[:16])}</code></td>"
        f"<td>{_format_time(entry.get('occurred_at'))}</td></tr>"
        for entry in entries
    )
    body = (
        '<p><a href="/">← cases</a></p>'
        "<h1>Audit</h1>" + incident + '<div class="grid"><div class="card"><h3>Chain</h3><dl>'
        f"<dt>Chain OK</dt><dd>{'yes' if chain_ok else 'no'}</dd>"
        f"<dt>Anchor status</dt><dd>{_esc(verification.get('anchor_status'))}</dd>"
        f"<dt>Anchor OK</dt><dd>{_esc(anchor_ok)}</dd>"
        f"<dt>Head hash</dt><dd><code>{_esc(verification.get('head_hash'))}</code></dd>"
        f"<dt>Anchor reason</dt><dd>{_esc(verification.get('anchor_reason'))}</dd>"
        '</dl></div><div class="card"><h3>Latest anchor</h3><dl>'
        f"<dt>Sequence</dt><dd>{_esc(latest.get('anchor_seq'))}</dd>"
        f"<dt>Head</dt><dd><code>{_esc(str(latest.get('head_hash') or '')[:24])}</code></dd>"
        f"<dt>Anchored at</dt><dd>{_format_time(latest.get('anchored_at'))}</dd>"
        f"<dt>Sink</dt><dd>{_esc(latest.get('sink'))}</dd></dl></div></div>"
        + (
            f"<h2>Run metrics</h2><p>Events ingested: {_esc(metrics.get('events_ingested'))} · "
            f"open cases: {_esc(metrics.get('cases_open'))} · dead letters: "
            f"{_esc(metrics.get('dead_letter_depth'))}</p>"
            if metrics
            else ""
        )
        + "<h2>Entries</h2>"
        + (
            "<table><thead><tr><th>Seq</th><th>Event</th><th>Role</th><th>Hash</th>"
            "<th>Occurred</th></tr></thead><tbody>" + rows + "</tbody></table>"
            if rows
            else "<p>No audit entries yet.</p>"
        )
    )
    return _page("Audit", body, run_id=run_id, active="audit").decode("utf-8")


def _csrf_token(run_id: str) -> str:
    return hashlib.sha256(f"{CSRF_SECRET}:{run_id}".encode()).hexdigest()


def render_scenarios(
    items: list[dict[str, Any]],
    *,
    run_id: str = DEFAULT_RUN_ID,
    csrf: str = "",
    api_error: str | None = None,
) -> str:
    cards = []
    for item in items:
        scenario = item.get("scenario") or {}
        scenario_id = _esc(item.get("scenario_id") or scenario.get("scenario_id"))
        status = _esc(item.get("status"))
        offset = _esc(item.get("offset"))
        speed = _esc(item.get("speed"))
        cards.append(
            '<div class="card">'
            f"<h3>{_esc(scenario.get('name') or scenario_id)}</h3>"
            "<dl>"
            f"<dt>Scenario</dt><dd><code>{scenario_id}</code></dd>"
            f"<dt>Status</dt><dd><strong>{status}</strong></dd>"
            f"<dt>Offset</dt><dd>{offset}</dd><dt>Speed</dt><dd>{speed}</dd>"
            f"<dt>Run</dt><dd><code>{_esc(item.get('run_id'))}</code></dd>"
            f"<dt>Seed</dt><dd>{_esc(scenario.get('seed'))}</dd>"
            f"<dt>Days</dt><dd>{_esc(scenario.get('days'))}</dd>"
            f"<dt>Noise profile</dt><dd>{_esc(scenario.get('noise_profile'))}</dd>"
            "</dl>"
            '<form method="post" class="inline" action="/scenarios/'
            f'{scenario_id}/start"><input type="hidden" name="csrf" value="{_esc(csrf)}">'
            '<button type="submit">Start</button></form> '
            '<form method="post" class="inline" action="/scenarios/'
            f'{scenario_id}/pause"><input type="hidden" name="csrf" value="{_esc(csrf)}">'
            '<button type="submit">Pause</button></form> '
            '<form method="post" class="inline" action="/scenarios/'
            f'{scenario_id}/resume"><input type="hidden" name="csrf" value="{_esc(csrf)}">'
            '<button type="submit">Resume</button></form> '
            '<form method="post" class="inline" action="/scenarios/'
            f'{scenario_id}/reset"><input type="hidden" name="csrf" value="{_esc(csrf)}">'
            '<button type="submit">Reset (new run)</button></form>'
            "</div>"
        )
    error = f'<div class="error" role="alert">{_esc(api_error)}</div>' if api_error else ""
    body = (
        '<p><a href="/">← cases</a></p><h1>Demo scenarios</h1>'
        '<div class="notice">Profile A and profile B are reported separately; the Phase 7 '
        "profile-B shift finding is not merged into a combined claim. Reset starts a new run "
        "and never deletes events or audit rows.</div>"
        + error
        + ("".join(cards) or "<p>No scenarios.</p>")
    )
    return _page("Scenarios", body, run_id=run_id, active="scenarios").decode("utf-8")


def _not_found(message: str, status: int = 404, run_id: str = DEFAULT_RUN_ID) -> tuple[int, bytes]:
    body = f'<div class="error" role="alert">{_esc(message)}</div>'
    return status, _page("Not found", body, run_id=run_id)


class Handler(BaseHTTPRequestHandler):
    server_version = "immune-ui/1.0"

    def _client(self, role: str = "viewer") -> QueryClient:
        return QueryClient(QUERY_URL, role=role)

    def _send(
        self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8"
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "form-action 'self'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _run_id(self, params: dict[str, list[str]]) -> str:
        return (params.get("run_id") or [os.getenv("IMMUNE_RUN_ID", DEFAULT_RUN_ID)])[0]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        path = parsed.path
        run_id = self._run_id(params)
        client = self._client()
        try:
            if path == "/healthz":
                self._send(200, b'{"status":"ok","service":"immune-ui"}', "application/json")
                return
            if path == "/":
                status = (params.get("status") or [""])[0] or None
                archetype = (params.get("archetype_family") or [""])[0] or None
                cursor = (params.get("cursor") or [""])[0] or None
                cases = client.cases(
                    run_id, status=status, archetype_family=archetype, cursor=cursor
                )
                gaps: list[dict[str, Any]] = []
                with contextlib.suppress(ApiError, ApiUnavailable):
                    gaps = list(client.watermarks(run_id).get("gaps", []))
                try:
                    alarms = list(client.alarms(run_id).get("items", []))
                except (ApiError, ApiUnavailable):
                    alarms = []
                try:
                    plans = list(client.plans(run_id).get("items", []))
                except (ApiError, ApiUnavailable):
                    plans = []
                try:
                    approvals = list(client.approvals(run_id).get("items", []))
                except (ApiError, ApiUnavailable):
                    approvals = []
                body = render_index(
                    list(cases.get("items", [])),
                    run_id,
                    gaps,
                    alarms,
                    plans,
                    approvals,
                    next_cursor=cases.get("next_cursor"),
                    status=status,
                    archetype_family=archetype,
                ).encode("utf-8")
                self._send(200, body)
                return
            if path.startswith("/cases/"):
                case_id = path.rsplit("/", 1)[-1]
                case = client.case(case_id)
                evidence = list(client.evidence(case_id).get("items", []))
                try:
                    tasks = list(client.tasks(case_id).get("items", []))
                except ApiError:
                    tasks = []
                plan = None
                if case.get("last_plan_id"):
                    try:
                        plan = client.plan(str(case["last_plan_id"]))
                    except ApiError:
                        plan = None
                try:
                    audit_items = list(
                        client.audit(str(case.get("run_id") or run_id)).get("items", [])
                    )
                except (ApiError, ApiUnavailable):
                    audit_items = []
                body = render_case(
                    case,
                    evidence,
                    tasks,
                    plan=plan,
                    audit=audit_items,
                    run_id=str(case.get("run_id") or run_id),
                ).encode("utf-8")
                self._send(200, body)
                return
            if path.startswith("/plans/"):
                plan_id = path.rsplit("/", 1)[-1]
                plan = client.plan(plan_id)
                self._send(200, render_plan(plan).encode("utf-8"))
                return
            if path == "/learning":
                report = client.learning(run_id)
                self._send(200, render_learning(report, run_id=run_id).encode("utf-8"))
                return
            if path == "/audit":
                verification = client.audit_verify(run_id)
                entries = list(client.audit(run_id).get("items", []))
                try:
                    metrics = client.metrics(run_id)
                except (ApiError, ApiUnavailable):
                    metrics = None
                body = render_audit(verification, entries, metrics=metrics, run_id=run_id).encode(
                    "utf-8"
                )
                self._send(200, body)
                return
            if path == "/scenarios":
                if not DEMO_MODE:
                    status_code, body = _not_found("Not found.", run_id=run_id)
                    self._send(status_code, body)
                    return
                payload = client.scenarios()
                body = render_scenarios(
                    list(payload.get("items", [])),
                    run_id=run_id,
                    csrf=_csrf_token(run_id),
                ).encode("utf-8")
                self._send(200, body)
                return
            status_code, body = _not_found("Not found.", run_id=run_id)
            self._send(status_code, body)
        except ApiError as exc:
            if exc.status == 404:
                status_code, body = _not_found(exc.detail, 404, run_id)
            else:
                message = f"{exc.code}: {exc.detail}"
                status_code, body = (
                    502,
                    _page(
                        "API error",
                        f'<div class="error" role="alert">{_esc(message)}</div>',
                        run_id=run_id,
                    ),
                )
            self._send(status_code, body)
        except ApiUnavailable:
            status_code, body = (
                503,
                _page(
                    "API unavailable",
                    '<div class="error" role="alert">The Query API is unavailable. '
                    "Check the API health and retry.</div>",
                    run_id=run_id,
                ),
            )
            self._send(status_code, body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if not DEMO_MODE:
            status_code, body = _not_found("Not found.")
            self._send(status_code, body)
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(min(length, 4096)).decode("utf-8", errors="replace")
        form = parse_qs(raw)
        run_id = (form.get("run_id") or [os.getenv("IMMUNE_RUN_ID", DEFAULT_RUN_ID)])[0]
        csrf = (form.get("csrf") or [""])[0]
        if not secrets.compare_digest(csrf, _csrf_token(run_id)):
            status_code, body = _not_found("Invalid CSRF token.", 403, run_id)
            self._send(status_code, body)
            return
        parts = [part for part in path.split("/") if part]
        if (
            len(parts) != 4
            or parts[0] != "scenarios"
            or parts[2]
            not in {
                "start",
                "pause",
                "resume",
                "reset",
            }
        ):
            status_code, body = _not_found("Not found.", run_id=run_id)
            self._send(status_code, body)
            return
        scenario_id, operation = parts[1], parts[2]
        try:
            self._client(role="admin").scenario_action(
                scenario_id, operation, idempotency_key=secrets.token_urlsafe(24)
            )
        except (ApiError, ApiUnavailable) as exc:
            message = f"{getattr(exc, 'code', 'UNAVAILABLE')}: {getattr(exc, 'detail', str(exc))}"
            status_code, body = (
                502,
                _page(
                    "Scenario error",
                    f'<div class="error" role="alert">{_esc(message)}</div>',
                    run_id=run_id,
                    active="scenarios",
                ),
            )
            self._send(status_code, body)
            return
        self.send_response(303)
        self.send_header("Location", "/scenarios")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(os.getenv("IMMUNE_UI_PORT", "8501"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
