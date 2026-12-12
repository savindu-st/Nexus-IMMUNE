# New detection holdout — signed access record template

**Status:** template, not signed. Keep the completed record in the dataset directory and
link it from the work-package evidence. Decision 2 authorizes a new holdout for a precision
claim only after Stage A exits; do not generate or evaluate it until A1–A5 are classified and
both signatures below exist.

## 1. Identity

| Field | Value |
|---|---|
| Protocol version | `improvement-protocol.v1` |
| Protocol SHA-256 | `<64 lowercase hex>` |
| Split | `detection_holdout` |
| Scenario | `configs/scenarios/improvement_holdout_candidate.yaml` |
| Dataset ID | `<ds-...>` |
| Manifest SHA-256 | `<64 lowercase hex>` |
| Truth SHA-256 | `<64 lowercase hex>` |
| Split config SHA-256 | `<64 lowercase hex>` |
| Code version | `<git commit>` |
| Generator host | `<host class>` |
| Generated at (UTC) | `<YYYY-MM-DDTHH:MM:SSZ>` |

## 2. Power and analysis

| Field | Value |
|---|---|
| Target eligible episodes | 320 |
| Minimum per archetype | 40 |
| Precision target | 0.80 |
| Recall floor | 0.75 |
| Maximum unresolved rate | 0.20 |
| Primary metric | `case_precision_injection_only` |
| Precision test | one-proportion, `H0 = 0.70`, two-sided `α = 0.05`, power ≥ 0.95 |
| Shift gate | precision drop ≤ 10 points, recall drop ≤ 15 points |
| Multiple comparisons | Holm within the pre-registered family |
| Post-unseal tuning | 0 |

## 3. Frozen artifacts

| Artifact | SHA-256 |
|---|---|
| Baseline | `<64 lowercase hex>` |
| Innate/rules | `<64 lowercase hex>` |
| Calibrator | `<64 lowercase hex>` |
| Case-identity policy | `<64 lowercase hex>` |
| Matcher/tolerance config | `<64 lowercase hex>` |

## 4. Sign-off

Both roles are required. A missing role refuses the unseal and writes a refusal to
`HOLDOUT_ACCESS.log`.

| Role | Name | Signature | Date (UTC) |
|---|---|---|---|
| Evaluation owner | | | |
| Project owner | | | |

By signing, the signers confirm that:

1. The protocol was frozen before any result was known.
2. The dataset identity matches the bound protocol identity.
3. No post-unseal tuning is permitted.
4. The holdout is opened once; a second evaluation needs a new protocol and a new record.
5. The learning holdout remains sealed.

## 5. Access log

The guard appends to `HOLDOUT_ACCESS.log` in the dataset directory. Expected entries:

- `dataset_generated`
- `seal_verified` (optional)
- `detection_holdout_opened` (exactly one)
- `detection_holdout_read` (evaluation)
- `evaluation_refused` (any refused attempt)

A refused evaluation must leave no `metrics.json` behind.
