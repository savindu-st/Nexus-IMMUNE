# IMMUNE — Five-Minute Demo Video Script

**Target runtime:** 4:48 (hard limit 5:00) · **Format:** screen recording with live voice ·
**Picture:** 1920×1080, 30 fps · **Audio:** one microphone, no music required.

This script is built for the ideathon rubric: problem, solution, a live prototype, test
results against a baseline, and limitations/deployment. The prototype gets **two minutes** —
42% of the video — because the brief says production quality is not scored and the prototype
demonstration carries the most weight.

Every number below comes from the published reports. Do not improvise new figures on camera.
The full claim boundary is in [`known-limitations.md`](known-limitations.md); the reviewer path
is the README quickstart and [`runbook.md`](runbook.md).

---

## 1. Rubric map

| Rubric item | Time | What the judge sees | What the voiceover proves |
|---|---|---|---|
| **01 The problem** | 0:07–0:42 | Case queue, source-gap tile, a phantom-receipt case | Who is affected, why drift is expensive, why alerts do not fix it |
| **02 The solution** | 0:42–1:22 | Case + evidence card | The mechanism: twin, evidence, capacity, control boundary |
| **03 The prototype running** | 1:22–3:22 | Live console and live API calls | A real case from event to approval, plus a rejected write |
| **04 Test results** | 3:22–4:05 | Results card + published reports | Normal, stress/exception, powered holdout, baseline failure |
| **05 Limitations and deployment** | 4:05–4:38 | Known-limitations page | What is not done and what a warehouse rollout needs |
| **Close** | 4:38–4:48 | Queue + end card | The one idea to remember |

**The one-sentence pitch:** IMMUNE is a digital immune system for warehouse inventory that
turns a noisy event stream into evidence-backed cases, ranks them by benefit per minute, and
lets a human — never the engine — authorize a stock change.

**The differentiator to protect:** evidence before action, humans own consequences. The live
rejection in the 2:32 beat is the moment judges should remember. Do not cut it for time.

---

## 2. Before you record

### 2.1 Environment (T–20 minutes)

- [ ] Docker Engine 24+ with Compose v2 is running; ports `8000`, `8501` and `55432` are free.
- [ ] Start from a clean demo database: `docker compose down -v` **only if you intend to
      delete demo data**, then `docker compose up --build --wait`. Wait for
      `postgres`, `api`, `worker`, `control-writer`, `simulator` and `ui` to be healthy.
- [ ] Open <http://localhost:8501>. Confirm the queue is populating and the player is running
      on `/scenarios`. The seven-day scenario plays in roughly ten real minutes.
- [ ] Confirm the API: `curl -fsS http://localhost:8000/healthz` and
      `curl -fsS http://localhost:8000/readyz`.
- [ ] Pick the case **before** recording. Prefer a **phantom receipt** with a complete
      evidence card and a linked plan. Use the queue filter `Archetype: phantom_receipt` to
      find one. Open it once to confirm the evidence card, plan and audit entries render, then
      leave it open on the evidence card for the cold open.
- [ ] Confirm the case is still actionable: status `TRIAGED` or `AWAITING_APPROVAL`, with a
      current `last_plan_id`. Note the full `case_id`, `plan_id` and `version` in a scratch
      file. Do not approve it during the dry run.
- [ ] Warm the routes: open the plan and audit pages once, then return to the case. This
      avoids a first-load delay on camera.
- [ ] Pre-type the terminal commands (§5) in separate shells. Use a clean prompt and a
      18–20 pt monospace font.
- [ ] Browser: 110–125% zoom, bookmarks bar hidden, one clean window, no personal tabs,
      notifications off, screen saver off.
- [ ] Microphone test. Record 10 seconds, play it back, confirm no clipping or fan noise.
- [ ] Close Slack, mail, calendar and anything that can pop up.

### 2.2 Take plan (recommended)

Record in three takes; splice on the beat, not mid-sentence.

1. **Browser take:** 0:00–2:32 and 3:02–4:48. Narrate live.
2. **Terminal take:** 2:32–3:02. The approval call and the rejected control event.
3. **Pickups:** the post-approval case/audit view, or any line you fluffed.

The result is still a real screen recording of the committed demo, not a slide deck. If you
prefer one take, pre-open the terminal window and use `Alt-Tab` on the cue. If the case advances
between takes, pause the player on `/scenarios` before the approval take and resume after; the
approval and audit are still real, only the demo clock is paused.

### 2.3 If the live case is missing

Do not wait on camera. Use any case with a complete evidence card and a linked plan; the
mechanism is identical. Swap the one sentence that names the archetype:

> "Here's a **[phantom receipt / overdue putaway / negative available]** case. The evidence
> trail shows how the record and the physical event diverged."

If the queue is empty, open `/scenarios`, confirm the player is running, and wait. Do not run
SQL against the demo database. If the approval call fails because the plan is stale, refetch
the case, use the current `version` and `last_plan_id`, and retry. If it still fails, show the
failure and explain the binding — a rejected stale approval is a valid safety demo, but only
if you can explain it in one sentence.

---

## 3. Run of show

| Time | Section | On screen | What you do |
|---|---|---|---|
| 0:00–0:07 | Cold open | Case page + evidence card (pre-opened) | Hold on the card; do not navigate |
| 0:07–0:42 | **01 The problem** | Queue KPIs, filters, source gaps; lower-third `IMMUNE` | Click Queue; point at "Awaiting approval", "Source gaps", "Watermark age" |
| 0:42–1:22 | **02 The solution** | Case + evidence card | Click the case; point at the evidence fields; do not tour the plan yet |
| 1:22–1:37 | **03 Prototype** | `/scenarios` → case | Show the player state; return to the case |
| 1:37–2:12 | Prototype: case | Case page + evidence card | Open "Provenance and hashes"; point, do not read hashes aloud |
| 2:12–2:32 | Prototype: plan | Plan page, capacity ledger | Point at selected/deferred and the minute budget |
| 2:32–3:02 | Prototype: control | Terminal + case page | Approval call, then the 403 rejection |
| 3:02–3:22 | Prototype: audit | Audit page | Show chain OK, head hash, the entry list |
| 3:22–4:05 | **04 Test results** | Results card (or report tab) | Read the key rows; pause on the failure |
| 4:05–4:38 | **05 Limitations** | `docs/known-limitations.md` | Scroll the published table; do not hide the fails |
| 4:38–4:48 | Close | Queue + end card | Stop moving; deliver the last two lines |

---

## 4. Voiceover script

Read at roughly 140–150 words per minute. Pause after every number. Do not read hashes aloud;
point at them and say "this is the exact revision."

### 0:00–0:07 — Cold open

> On paper, this stock is available. On the floor, it's still on the dock.

*Visual: the phantom-receipt case is already open on the evidence card. Hold; no full-screen
title card yet.*

### 0:07–0:42 — 01 The problem

> Warehouse records and physical stock drift apart. A receipt posts but never gets put away.
> A scan is missed. A lot expires on paper but not in the aisle. Events arrive late, or out of
> order.
>
> The people accountable are the ones who pay: inventory controllers, QA, and the finance team
> that books the write-off. Counting everything is too expensive. Trusting the record is how
> shrink hides. In cold chain, that gap is a safety problem.
>
> So how do you find a gap you can't see?

*Visual: click Queue. Hover the KPI tiles left to right — Awaiting approval, Source gaps,
Watermark age. Then a slow scroll over the case table. Do not open a case yet.*

### 0:42–1:22 — 02 The solution

> IMMUNE is a digital immune system for warehouse inventory. It watches the event stream and
> keeps a time-aware belief about what should be on the shelf. When record and reality probably
> disagree, it opens a case, not an alert.
>
> Every case carries immutable evidence: the detector, the state revision, the exact values,
> the deadline. Triage ranks work by benefit per minute against a real shift budget. And the
> control boundary is absolute: the engine can read stock, but it cannot write it. A stock
> change needs a human, a bound single-use approval, and the control writer. No auto-approval.

*Visual: open the same case; point at the status pills, then the evidence card header (reason
code, detector family, π). Open "Provenance and hashes" for two seconds. Do not tour the plan
yet — the prototype shows it in context.*

### 1:22–1:37 — Prototype: the running system

> This is the real thing: a seeded seven-day warehouse, replaying through the same gateway,
> worker and PostgreSQL event log as the pilot — at about a thousand times real time.

*Visual: `/scenarios`, show a scenario card with the player running. Return to the same case.*

### 1:37–2:12 — Prototype: the case

> Here's a phantom receipt. The receipt is in the log, but no putaway scan followed. The twin
> doesn't call that theft — missing scans are normal. It records an overdue obligation, decays
> confidence, and only opens a case when the evidence crosses the line.
>
> The card: the reason code, detector family, calibrated probability, state revision and hash,
> baseline and shrinkage, and the exact GTIN, location, lot, quantity and deadline. It's
> immutable: a reviewer can reconstruct what the system believed, and why.

*Visual: case page. Point at "Reason code", "detector", "π", "State revision". Open
"Provenance and hashes"; point at "State hash", "Baseline context", "Shrinkage". Do not read
the hash.*

### 2:12–2:32 — Prototype: the plan

> Now the plan. Every item carries a benefit in cents and a cost in minutes. The plan ranks by
> benefit per minute, then fits the shift's controller, QA and supervisor budgets. Here's
> what's selected, what's deferred, and why. A new revision never overwrites the old plan.

*Visual: plan page. Point at "Capacity ledger", "Selected workload / controller capacity",
then the Selected and Deferred tables. Hover one row's minutes and benefit.*

### 2:32–3:02 — Prototype: the control boundary

> The console is read-only for stock changes. A human approves through the API. The approval
> is bound to the case, the action, target and parameters — and it's single use.
>
> Now watch the boundary. A control event sent straight to the public gateway is rejected:
> 403, CONTROL_PATH_REQUIRED. Only the control writer can write, and only with a bound,
> reserved approval. In shadow mode it records the result and changes nothing.

*Visual: terminal. Press Enter on the approval call; show `202` and `"status": "ACTIONED"`.
Then press Enter on the control-event call; show `403` and `CONTROL_PATH_REQUIRED`. Cut back
to the case page showing the updated status/approval.*

### 3:02–3:22 — Prototype: the audit

> Every decision lands in an append-only audit chain; the head hash verifies. The whole path
> is there: case, plan, approval, command.

*Visual: `/audit`. Show "Chain OK: Yes", the head hash, and the entry list. If no anchor
exists, do not mention the anchor; the chain is the claim.*

### 3:22–4:05 — 04 Test results

> Results. Demo cell: eight true positives, zero false positives, one unresolved — 0.889
> precision, 1.000 recall. Underpowered, so we ran the powered holdout:
> recall 0.856, precision 0.665 — below our 0.80 gate. Published as a fail.
>
> On 5,541 legitimate events, seven false alarms: 1.26 per thousand. In stress: no case during
> a source outage, one after recovery; the database rejects a reused approval; a lost WMS
> acknowledgement is reconciled without double-writing.
>
> And the baseline we did not beat: at the same minute budget, our triage policy delivered
> 33.86% less value than ABC cycle counting.

*Visual: full-screen results card (§6) or a browser tab on the committed report. Keep the
failure row visible for a full beat. Do not rush the word "fail."*

### 4:05–4:38 — 05 Limitations and deployment

> What it can't do yet: the evaluation is a simulator, not a live warehouse. Real-WMS writes
> are NO-GO until a no-write shadow period and a new decision. Learning hasn't earned a lift
> claim — the holdout is sealed. The 120-day reference evaluation is down from 4,379 to 2,014
> seconds — still 3.4 times over target. Load testing at 50 and 100 times is deferred by the
> owner.
>
> A rollout needs WMS integration, managed PostgreSQL with PITR, an external audit anchor, and
> controller training. One warehouse, one instance.

*Visual: scroll `docs/known-limitations.md`; land on the evaluation table and the operations
bullets. Do not cover the table with a callout.*

### 4:38–4:48 — Close

> The goal isn't autonomy. It's a smaller, better-aimed search — so a warehouse spends its
> minutes where the loss actually is. Evidence before action. Humans own consequences.

*Visual: return to the queue. Hold still. End card: IMMUNE — evidence before action.*

---

## 5. Terminal inserts

Use two shells, both from the repository root. Pre-type the commands before recording; press
Enter on the cue.

### 5.1 Approval through the explicit API

The console is deliberately read-only for stock changes. This is the only allowed path.

```bash
CASE_ID="<paste the full case id>"
PLAN_ID="<paste the linked plan id>"
VERSION="<paste the case version>"

curl -sS -X POST "http://localhost:8000/v1/cases/$CASE_ID/decision" \
  -H 'Content-Type: application/json' \
  -H 'X-Immune-Demo-Role: controller' \
  -H 'X-Immune-Demo-Approver-Ref: reviewer-1' \
  -H 'Idempotency-Key: demo-decision-1' \
  -d "{\"decision\":\"approve\",\"plan_id\":\"$PLAN_ID\",\"action_level\":\"L3\",\"action_type\":\"quarantine\",\"expected_case_version\":$VERSION}"
```

Expected: HTTP `202`, the case status becomes `ACTIONED`, the approval is bound, and the
control command starts `pending`. With the control writer running in shadow mode, it records
what would have happened without changing stock.

To fetch the IDs without leaving the browser, use the Query API:

```bash
curl -sS -H 'X-Immune-Demo-Role: viewer' \
  "http://localhost:8000/v1/cases?run_id=demo-7day-a&status=TRIAGED" | head -c 2000

# The case detail carries the current version and linked plan.
curl -sS -H 'X-Immune-Demo-Role: viewer' \
  "http://localhost:8000/v1/cases/$CASE_ID"
```

### 5.2 The rejected write

This is the strongest ten seconds in the video: a stock-changing event sent to the public
gateway is refused before it can touch inventory.

```bash
curl -sS -i -X POST http://localhost:8000/v1/events \
  -H 'Content-Type: application/json' \
  -H 'X-Immune-Demo-Role: ingest' \
  --data @tests/fixtures/events/adjustment.json
```

Expected: `HTTP/1.1 403 Forbidden` and a JSON body with
`"code": "CONTROL_PATH_REQUIRED"`. The check runs before any run or sequence validation, so
the fixture's run id does not matter.

If the fixture is unavailable, the equivalent test is:

```bash
uv run pytest -q \
  tests/integration/api/test_api.py::test_control_events_are_rejected_at_the_public_gateway
```

### 5.3 Optional audit verify

```bash
curl -sS -H 'X-Immune-Demo-Role: viewer' \
  'http://localhost:8000/v1/runs/demo-7day-a/audit/verify'
```

Expected: `"audit_chain_ok": true`. The anchor may be `none` on a fresh demo run; do not claim
an anchor unless the page shows one.

---

## 6. Results card

Show this as a clean full-screen table, or as a lower-third over the console. The rubric allows
a results table; the "no slides" rule applies to the prototype demonstration.

| Test | Result | Meaning |
|---|---|---|
| Demo cell (underpowered) | **0.889 precision · 1.000 recall** · 8 TP / 0 FP / 1 unresolved | The mechanism finds the injected cases with no false positives on this small cell |
| Powered holdout | **0.665 precision · 0.856 recall** · precision gate 0.80 | **Precision fails**; recall passes. Published unchanged |
| Normal traffic (legitimate control) | **7 false alarms / 5,541 legitimate events** · 1.26 per 1,000 | Descriptive specificity, not a production claim |
| Stress / exception | No case during a source outage; exactly one after recovery; reused approval rejected by the database; fake-WMS lost-ack path passes without double-writing | The safety and recovery paths hold under the tested faults |
| Baseline (equal minutes) | Our triage policy **−33.86% relative value vs ABC** (95% CI −56.76% to −12.04%) | **Triage count efficiency fails**; published unchanged |
| Determinism | `replay_equal=true`; sequential and two-worker replay agree | The same events produce the same canonical hashes |
| Recovery / audit | Archive restore, projection rebuild, DLQ replay, kill-between-snapshot-and-cursor, audit chain all pass locally | The operational story is tested, not asserted |
| Performance | 120-day reference: **2,013.796 s** evaluation (plus 252.033 s generation) | A 2.17× improvement over Phase 7, still **3.36×** over the 600 s target |

Sources: [`phase-7-report.md`](phases/phase-7-report.md) §3.3 and §4,
[`phase-8-report.md`](phases/phase-8-report.md) §2–§3,
[`known-limitations.md`](known-limitations.md), and the generated demo detection report under
`artifacts/reports/detection/eval-demo-a/report.md`.

**How to say the failure:** "Precision is our open problem. We published it, we did not tune on
the holdout, and the next step is precision remediation and, once the protocol is signed, a new
authorized holdout — not another leaderboard claim." That sentence is worth more than a hidden
fail.

---

## 7. Limitations and deployment — the short version

Say these four groups in order. Do not read the whole page.

1. **Evidence boundary.** The evaluation is a simulator. Real-WMS assisted writes are NO-GO.
   The adapter is contract-tested against a fake WMS; a real site needs a no-write shadow
   period and a superseding ADR.
2. **Statistical boundary.** Precision failed the 0.80 gate. Count efficiency failed. The
   learning result is exploratory and the learning holdout is sealed. These are published, not
   hidden.
3. **Operational boundary.** One warehouse, one instance. Managed PostgreSQL PITR and a
   real-site WMS are `not_run`. The projection swap is a maintenance-window pointer swap, not
   zero downtime. 50×/100× load and Docker notification/WMS-ack chaos are deferred.
4. **Rollout needs.** WMS integration, OIDC/RBAC and separation of duties, managed PostgreSQL
   with PITR, an external audit anchor, retention/archive, the runbook and drills, and
   controller/QA training on approvals and shift budgets.

If asked "what would you do first in a real warehouse?", answer: **a no-write shadow period on
one site**, with the existing WMS as the source of truth, to measure false alarms and controller
acceptance before enabling any assisted write.

---

## 8. Do not say

These are copied from the reviewer path and extended for the video. Breaking them costs more
credibility than any visual can buy.

- Do not claim the detector is production-ready. Precision **0.665049** failed the Phase 7
  gate; count efficiency **−33.86%** failed.
- Do not merge profile A and profile B, or hide the **11.68-point** shift finding.
- Do not claim learning lift. The holdout is sealed and the result is exploratory.
- Do not claim the **4,378.983 s** Phase 7 reference workload met the 600 s target. The current
  re-run is **2,013.796 s**, still **3.36×** over target.
- Do not claim real-WMS production readiness. The adapter is verified against a fake WMS only.
- Do not claim managed PITR, a real-site shadow or the deferred load/Docker chaos drills were
  exercised.
- Do not say "zero false positives" without the denominator. Say "zero on the demo cell" or
  "1.26 per thousand legitimate events."
- Do not say "AI" if you mean the calibrated detectors. There is no LLM in the decision path.
- Do not claim the system is "real-time" in production. Say the demo replays event time at
  about 1,000×.
- Do not say "beats ABC." It does not; that is the published negative result.

---

## 9. Fallback plan

| Failure | Recovery |
|---|---|
| Queue empty | Open `/scenarios`, confirm the player is running, wait; do not run SQL |
| No phantom-receipt case | Use any complete evidence card and swap the one archetype sentence |
| Plan is stale / approval 409 | Refetch the case, use the current `version` and `last_plan_id`, retry; explain the binding |
| API unreachable | Continue the browser narration; record the terminal insert later against the same case |
| Audit page has no anchor | Show `Chain OK: Yes`; say "the chain verifies"; do not mention the anchor |
| Live demo fails entirely | Cut to a pre-recorded clip of the same committed demo and label it "recorded from the committed demo"; never fake a live result |

---

## 10. Judge Q&A (keep these in your head)

**"Isn't this just another dashboard?"**
No. A dashboard shows numbers. IMMUNE keeps a time-aware belief, opens a case only when the
evidence crosses a line, attaches an immutable evidence card, ranks the work under a capacity
budget, and enforces a human-only write path. The console is read-only for stock changes.

**"How is this different from WMS or ERP alerts?"**
The WMS records what it was told. IMMUNE treats missing scans as weak evidence, not proof,
and reconciles late, duplicate and out-of-order events in event time. Alerts become cases with
provenance; the engine never writes stock.

**"What about false positives?"**
On 5,541 legitimate events we raised 7 false alarms — 1.26 per 1,000. On the demo cell, 0 false
positives. On the powered holdout, precision was 0.665, below our 0.80 gate. Precision is the
open problem; we publish it.

**"How do you know the evaluation is honest?"**
Pre-registered protocol, sealed holdout opened once, confidence intervals, negative controls,
and published failures. We did not reopen the holdout or tune on it after unsealing.

**"Does it use AI / an LLM?"**
No LLM in the decision path. Calibrated statistical detectors and explainable innate rules;
the path is deterministic and replayable. Learning uses outcomes only and is exploratory.

**"Can it write to our WMS?"**
Not for a real site in this build. The control writer is the only write path, and real-WMS
assisted writes are NO-GO until a no-write shadow period and a superseding decision. The
fake-WMS adapter covers timeout, lost acknowledgement, duplicate and 5xx paths without
double-writing.

**"What does a pilot need?"**
One warehouse, one instance, managed PostgreSQL 16 with PITR, OIDC, TLS, mounted secrets, an
external audit anchor, and the runbook/drills. No broker at this scale. The pilot package is in
`docs/pilot/`.

**"What's next?"**
Precision remediation, then a new authorized holdout once the protocol is signed; performance
from 2,014 s toward 600 s; the deferred load/chaos drills; and a real-site shadow period before
any assisted write.

**"What is the strongest result?"**
The safety chain: zero unapproved writes and 100% evidence cards across the evaluated cells,
a database that rejects approval reuse, and `replay_equal=true`. Recall on the powered holdout
is 0.856; precision is the gap we are fixing.

---

## 11. Optional 60-second cut

For a preliminary round or a teaser. Same claims, no new numbers.

| Time | Line |
|---|---|
| 0:00 | "On paper, this stock is available. On the floor, it's still on the dock." |
| 0:06 | "Warehouse records drift from physical stock. Controllers hunt the gap with too many alerts and too little evidence." |
| 0:15 | "IMMUNE keeps a time-aware belief, opens an evidence-backed case when record and reality disagree, and ranks the work by benefit per minute." |
| 0:26 | "The engine can read stock. It cannot write it. A human approves; the control writer executes; the audit chain records it." |
| 0:36 | "Live: a phantom receipt becomes a case with an immutable evidence card. A control event sent straight to the gateway is rejected — 403." |
| 0:47 | "Our powered holdout recall is 0.856. Precision is 0.665, below our 0.80 gate — published, not hidden." |
| 0:55 | "Evidence before action. Humans own consequences." |

---

## 12. End card and description

**End card:** `IMMUNE — evidence before action · humans own consequences`

**Video description (copy-paste):**

> IMMUNE is a digital immune system for warehouse inventory. It watches the event stream,
> keeps a time-aware belief about what should be on the shelf, turns probable divergence into
> evidence-backed cases, and requires a bound, single-use human approval before any stock
> change. This demo runs the committed seven-day scenario end to end: a phantom receipt becomes
> a case, a capacity plan ranks the response, a human approves through the API, and the public
> gateway rejects an unapproved control event. Results are reported against pre-registered
> gates — including a published precision failure (0.665 vs 0.80) and a count-efficiency
> failure (−33.86%). Evaluation is a simulator; real-WMS writes remain NO-GO.

---

## 13. Teleprompter cut

Print this page only; it has no production directions. Timecodes are cues, not hard cuts.
Read at 140–150 words per minute; the spoken text is about 4:35, leaving roughly 20 seconds for
navigation and pauses.

**[0:00] Cold open**

On paper, this stock is available. On the floor, it's still on the dock.

**[0:07] 01 The problem**

Warehouse records and physical stock drift apart. A receipt posts but never gets put away.
A scan is missed. A lot expires on paper but not in the aisle. Events arrive late, or out of
order.

The people accountable are the ones who pay: inventory controllers, QA, and the finance team
that books the write-off. Counting everything is too expensive. Trusting the record is how
shrink hides. In cold chain, that gap is a safety problem.

So how do you find a gap you can't see?

**[0:42] 02 The solution**

IMMUNE is a digital immune system for warehouse inventory. It watches the event stream and
keeps a time-aware belief about what should be on the shelf. When record and reality probably
disagree, it opens a case, not an alert.

Every case carries immutable evidence: the detector, the state revision, the exact values,
the deadline. Triage ranks work by benefit per minute against a real shift budget. And the
control boundary is absolute: the engine can read stock, but it cannot write it. A stock
change needs a human, a bound single-use approval, and the control writer. No auto-approval.

**[1:22] Prototype: the running system**

This is the real thing: a seeded seven-day warehouse, replaying through the same gateway,
worker and PostgreSQL event log as the pilot — at about a thousand times real time.

**[1:37] Prototype: the case**

Here's a phantom receipt. The receipt is in the log, but no putaway scan followed. The twin
doesn't call that theft — missing scans are normal. It records an overdue obligation, decays
confidence, and only opens a case when the evidence crosses the line.

The card: the reason code, detector family, calibrated probability, state revision and hash,
baseline and shrinkage, and the exact GTIN, location, lot, quantity and deadline. It's
immutable: a reviewer can reconstruct what the system believed, and why.

**[2:12] Prototype: the plan**

Now the plan. Every item carries a benefit in cents and a cost in minutes. The plan ranks by
benefit per minute, then fits the shift's controller, QA and supervisor budgets. Here's
what's selected, what's deferred, and why. A new revision never overwrites the old plan.

**[2:32] Prototype: the control boundary**

The console is read-only for stock changes. A human approves through the API. The approval
is bound to the case, the action, target and parameters — and it's single use.

Now watch the boundary. A control event sent straight to the public gateway is rejected:
403, CONTROL_PATH_REQUIRED. Only the control writer can write, and only with a bound,
reserved approval. In shadow mode it records the result and changes nothing.

**[3:02] Prototype: the audit**

Every decision lands in an append-only audit chain; the head hash verifies. The whole path
is there: case, plan, approval, command.

**[3:22] 04 Test results**

Results. Demo cell: eight true positives, zero false positives, one unresolved — 0.889
precision, 1.000 recall. Underpowered, so we ran the powered holdout:
recall 0.856, precision 0.665 — below our 0.80 gate. Published as a fail.

On 5,541 legitimate events, seven false alarms: 1.26 per thousand. In stress: no case during
a source outage, one after recovery; the database rejects a reused approval; a lost WMS
acknowledgement is reconciled without double-writing.

And the baseline we did not beat: at the same minute budget, our triage policy delivered
33.86% less value than ABC cycle counting.

**[4:05] 05 Limitations and deployment**

What it can't do yet: the evaluation is a simulator, not a live warehouse. Real-WMS writes
are NO-GO until a no-write shadow period and a new decision. Learning hasn't earned a lift
claim — the holdout is sealed. The 120-day reference evaluation is down from 4,379 to 2,014
seconds — still 3.4 times over target. Load testing at 50 and 100 times is deferred by the
owner.

A rollout needs WMS integration, managed PostgreSQL with PITR, an external audit anchor, and
controller training. One warehouse, one instance.

**[4:38] Close**

The goal isn't autonomy. It's a smaller, better-aimed search — so a warehouse spends its
minutes where the loss actually is. Evidence before action. Humans own consequences.
