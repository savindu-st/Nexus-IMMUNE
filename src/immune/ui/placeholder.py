"""Minimal Phase 1 UI.

The UI calls the versioned Query API only; it never imports the domain, application or
adapters. It is intentionally small: a case queue, case detail, evidence cards and the
provisional/final marker. The full Streamlit UI arrives in Phase 8.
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
        f'<body><main><h1>IMMUNE</h1><p class="badge">Phase 1 vertical slice</p>'
        f"{body}</main></body></html>"
    ).encode()


def _badge(provisional: bool) -> str:
    if provisional:
        return '<span class="badge provisional">provisional</span>'
    return '<span class="badge final">final</span>'


def render_index(
    cases: list[dict[str, Any]],
    run_id: str,
    gaps: list[dict[str, Any]] | None = None,
    alarms: list[dict[str, Any]] | None = None,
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
    return _page(
        "IMMUNE — Case queue",
        f"<p>Run <code>{html.escape(run_id)}</code></p><h2>Case queue</h2>{table}"
        f"{alarm_block}{gap_block}",
    ).decode("utf-8")


def render_case(case: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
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
        "<h2>Evidence</h2>" + ("".join(cards) or "<p>No evidence yet.</p>")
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
                body = render_case(case, evidence.get("items", [])).encode("utf-8")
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
                body = render_index(payload.get("items", []), RUN_ID, gaps, alarms).encode("utf-8")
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
