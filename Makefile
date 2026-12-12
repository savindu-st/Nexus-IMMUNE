SHELL := /bin/bash
.DEFAULT_GOAL := help
UV ?= uv
PYTEST ?= $(UV) run pytest
ALEMBIC ?= $(UV) run alembic
COMPOSE ?= docker compose
P7_WORKERS ?= 1
UI_NPM ?= npm
FRONTEND_DIR ?= frontend
NODE_MODULES := $(FRONTEND_DIR)/node_modules
export PYTHONHASHSEED := 0
export OMP_NUM_THREADS := 1
export OPENBLAS_NUM_THREADS := 1
export MKL_NUM_THREADS := 1
export NUMEXPR_NUM_THREADS := 1

.PHONY: help setup lock schemas freeze-events lint format typecheck test-imports test-unit test-property test-contract test-golden test-api test-security test-recovery test-perf test-compose-config test-eval test-eval-perf test-eval-diagnostics test-eval-invariants test-detection test-detection-perf test-triage test-triage-perf test-learning test-learning-perf test-phase7 test-phase7-chaos test-openapi test-ui test-wms test-pilot test-demo test-phase8 test test-perf-budget security migrate migrate-check test-db-invariants demo demo-db demo-phase2 demo-db-phase2 eval-dataset eval-demo eval-demo-db eval eval-report eval-perf eval-perf-14d eval-perf-120 eval-perf-reference eval-profile eval-diagnostics improvement-b4 improvement-d5 improvement-e1 eval-scale eval-scale-smoke eval-holdout verify-replay detect-eval detect-eval-powered detect-eval-shifted triage-eval learning-eval learning-perf demo-phase5 demo-phase6 verify-phase0 verify-phase1 verify-phase2 verify-phase3 verify-phase4 verify-phase5 verify-phase6 verify-phase7 verify-improvements verify-phase8 phase7-chaos phase8-shadow runbook-drills demo-up demo-down demo-reset demo-status pilot-up pilot-down db-local-up db-local-down compose-up compose-down compose-smoke clean

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nIMMUNE targets\n\n"} /^[a-zA-Z0-9_-]+:.*##/ {printf "  \033[36m%-24s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""

setup: ## Install the locked environment
	$(UV) sync --frozen

lock: ## Refresh uv.lock
	$(UV) lock

schemas: ## Regenerate committed JSON Schema files
	$(UV) run python scripts/generate_schemas.py

freeze-events: schemas ## Regenerate and freeze the v1 event contract
	$(UV) run python scripts/freeze_events.py

lint: ## Ruff lint and format check
	$(UV) run ruff check src tests scripts
	$(UV) run ruff format --check src tests scripts

format: ## Format the tree
	$(UV) run ruff check --fix src tests scripts
	$(UV) run ruff format src tests scripts

typecheck: ## mypy
	$(UV) run mypy src

test-imports: ## Enforce the dependency rule
	$(UV) run lint-imports

test-unit: ## Unit tests
	$(PYTEST) -m unit

test-property: ## Hypothesis property tests
	$(PYTEST) -m property

test-contract: ## Event/OpenAPI contract tests
	$(PYTEST) -m contract

test-golden: ## Canonical JSON and golden hashes
	$(PYTEST) -m golden

test-api: ## In-process API tests
	$(PYTEST) -m api

test-security: ## Privacy, forbidden-key and secret-scan tests
	$(PYTEST) -m security

test-recovery: ## Phase 2 snapshot, cursor, gap and dead-letter tests
	$(PYTEST) -m recovery

test-perf: ## Phase 2 reference workload p95 gate
	$(PYTEST) -m perf

test-eval: ## Phase 3 evaluation spine tests
	$(PYTEST) -m eval

test-eval-diagnostics: ## A1/A2/A4/A5 diagnostics and case calibration tests
	$(PYTEST) tests/unit/test_eval_diagnostics.py tests/unit/test_case_calibration.py

test-eval-invariants: ## A3 unresolved-denominator and disposition invariants
	$(PYTEST) tests/unit/test_eval_invariants.py

test-perf-budget: ## C7 14-day/100-SKU median-of-three performance budget
	$(PYTEST) -m perf_budget -q -s

test-eval-perf: ## Phase 3 seven-day evaluation slice
	$(PYTEST) -m eval_perf -q -s

test-detection: ## Phase 4 innate, feature, baseline, detector, calibration and tournament tests
	$(PYTEST) -m detection

test-detection-perf: ## Phase 4 detection slice with candidate rate and latency
	$(PYTEST) -m detection_perf -q -s

test-triage: ## Phase 5 lifecycle, cost, planner, approval, control and API tests
	$(PYTEST) tests/unit/test_case_lifecycle.py tests/unit/test_case_identity.py tests/unit/test_triage_policy.py tests/unit/test_triage_planner.py tests/unit/test_triage_approval.py tests/unit/test_triage_curve.py tests/unit/test_triage_portfolio.py tests/integration/api/test_triage_api.py

test-triage-perf: ## Phase 5 5,000-case plan performance slice
	$(PYTEST) -m perf tests/perf/test_phase5_triage_perf.py -q -s

test-learning: ## Phase 6 labels, fitness, memory, checkpoint, audit and API tests
	$(PYTEST) -m learning

test-learning-perf: ## Phase 6 checkpoint, IPW and memory performance slice
	$(PYTEST) -m learning_perf -q -s

test-phase7: ## Phase 7 campaign, statistics, archive, DLQ and holdout-guard tests
	$(PYTEST) -m "phase7 and not phase7_chaos"

test-phase7-chaos: ## Phase 7 in-process stress and chaos tests
	$(PYTEST) -m phase7_chaos -q -s

test-openapi: ## Validate Query/gateway/demo OpenAPI against the FastAPI app
	$(UV) run python scripts/check_openapi.py

$(NODE_MODULES): $(FRONTEND_DIR)/package.json $(FRONTEND_DIR)/package-lock.json
	cd $(FRONTEND_DIR) && $(UI_NPM) ci

ui-install: $(NODE_MODULES) ## Install the React console dependencies

ui-lint: $(NODE_MODULES) ## React console lint
	cd $(FRONTEND_DIR) && $(UI_NPM) run lint

ui-typecheck: $(NODE_MODULES) ## React console TypeScript check
	cd $(FRONTEND_DIR) && $(UI_NPM) run typecheck

ui-test-frontend: $(NODE_MODULES) ## React console unit and DOM tests
	cd $(FRONTEND_DIR) && $(UI_NPM) run test

ui-build: $(NODE_MODULES) ## Build the React console static assets
	cd $(FRONTEND_DIR) && $(UI_NPM) run build

test-ui-python: ## Console BFF, allowlist, CSRF and contract tests
	$(PYTEST) tests/unit/test_ui.py tests/integration/contract/test_ui_contract.py

test-ui: ui-lint ui-typecheck ui-test-frontend ui-build test-ui-python ## React console lint, tests, build and BFF contract

test-wms: ## Phase 8 fake-WMS fault matrix and read adapter
	$(PYTEST) -m wms

test-pilot: ## Phase 8 OIDC, RBAC, secrets and anchor tests
	$(PYTEST) -m pilot

test-demo: ## Phase 8 scenario player, demo API and seed/play tests
	$(PYTEST) -m demo

test-phase8: ## Phase 8 end-to-end and runbook integration tests
	$(PYTEST) -m phase8

test-compose-config: ## Validate the Compose file and bindings
	$(PYTEST) -m compose tests/integration/test_compose_config.py

test: test-unit test-property test-contract test-golden test-api ## All non-database tests

security: test-security ## Secret scan, dependency audit and privacy tests
	$(UV) run python scripts/check_secrets.py
	$(UV) run pip-audit --skip-editable

migrate: ## Apply migrations to IMMUNE_DATABASE_URL
	$(ALEMBIC) upgrade head

migrate-check: ## Apply migrations from an empty database and verify the head
	$(UV) run python scripts/migrate_check.py

test-db-invariants: ## Approval, audit, grant and role tests
	$(PYTEST) -m db tests/integration/db

demo: ## Run the Phase 1 vertical slice in memory
	$(UV) run python -m immune.adapters.demo

demo-db: ## Run the Phase 1 slice against IMMUNE_DATABASE_URL
	$(UV) run python -m immune.adapters.demo --database-url "$$IMMUNE_DATABASE_URL" --json

demo-phase2: ## Run the Phase 2 event-time scenario in memory
	$(UV) run python -m immune.adapters.demo_phase2

demo-db-phase2: ## Run the Phase 2 scenario against IMMUNE_DATABASE_URL
	$(UV) run python -m immune.adapters.demo_phase2 --database-url "$$IMMUNE_DATABASE_URL" --json

eval-dataset: ## Generate or reuse the Phase 3 demo dataset
	$(UV) run python -m immune.eval dataset

eval-demo: ## Generate, evaluate and report the Phase 3 demo
	$(UV) run python -m immune.eval demo

eval-demo-db: ## Run the Phase 3 demo against IMMUNE_DATABASE_URL
	$(UV) run python -m immune.eval demo --database-url "$$IMMUNE_DATABASE_URL"

eval: eval-demo ## Alias for the Phase 3 demo evaluation

eval-report: ## Re-run the Phase 3 demo and write JSON/Markdown reports
	$(UV) run python -m immune.eval demo

eval-perf: ## Seven-day Phase 3 evaluation slice with timings
	$(UV) run python -m immune.eval perf --days 7 --sku-count 100

eval-perf-14d: ## C7 14-day/100-SKU evaluation slice with timings
	$(UV) run python -m immune.eval perf --scenario configs/scenarios/eval_calibration_powered.yaml --days 14 --sku-count 100 --tick-minutes 1

eval-profile: ## C1 committed 7/14-day profile with top cumulative functions
	$(UV) run python scripts/profile_eval.py --days 7 --days 14 --sku-count 100 --tick-minutes 1

eval-diagnostics: ## A1/A2/A5 unmatched, duplicate and FN diagnostics on the demo cell
	$(UV) run python -m immune.eval diagnostics --out artifacts --no-cache --strict

eval-perf-120: ## 120-day calibration workload with one-minute ticks
	$(UV) run python -m immune.eval perf --days 120 --tick-minutes 1 --sku-count 400

eval-perf-reference: ## Phase 7 reference workload from the scenario file
	$(UV) run python -m immune.eval perf --scenario configs/scenarios/eval_reference_120d.yaml --out artifacts

detect-eval: ## Phase 4 detection tournament on the demo calibration dataset
	$(UV) run python -m immune.eval detect --out artifacts

detect-eval-powered: ## Phase 4 detection tournament with 30 injections per archetype
	$(UV) run python -m immune.eval detect --scenario configs/scenarios/eval_calibration.yaml --training-scenario configs/scenarios/eval_legitimate.yaml --out artifacts

detect-eval-shifted: ## Phase 4 detection on the profile-B shifted calibration seed
	$(UV) run python -m immune.eval detect --scenario configs/scenarios/eval_calibration_shifted.yaml --noise configs/noise/profile-b.v1.yaml --training-scenario configs/scenarios/eval_legitimate.yaml --out artifacts

triage-eval: ## D1-D4 faithful equal-budget curve with ABC-only, oracle and hybrid arms
	$(UV) run python -m immune.eval triage-curve --out artifacts

improvement-b4: ## B4 calibration precision iteration (no holdout)
	$(UV) run python scripts/improvement_b4_calibration.py --out artifacts/reports/improvements/B4

improvement-d5: ## D5 count-efficiency re-run and production decision
	$(UV) run python scripts/improvement_d5_count_efficiency.py --out artifacts/reports/improvements/D5

improvement-e1: ## E1 powered false-alarm study on the legitimate scenario
	$(UV) run python scripts/improvement_e1_false_alarms.py --out artifacts/reports/improvements/E1

learning-eval: ## Phase 6 learning report (demo split; holdout stays sealed)
	$(UV) run python -m immune.eval learning-eval --out artifacts

learning-perf: ## Phase 6 checkpoint and IPW performance slice
	$(PYTEST) -m learning_perf -q -s

eval-scale: ## Phase 7 calibration/self/shift campaign (holdout stays sealed)
	$(UV) run python -m immune.eval campaign --workers $(P7_WORKERS) --resume --out artifacts

eval-scale-smoke: ## Reduced Phase 7 campaign on the same code path for CI
	$(UV) run python -m immune.eval campaign --matrix configs/eval/phase7_campaign_smoke.v1.yaml --calibration-only --folds 2 --resamples 100 --max-cells 3 --out artifacts

eval-holdout: ## One-time powered holdout run (requires the signed unseal record)
	$(UV) run python -m immune.eval campaign --holdout --signoff-role evaluation_owner --signoff-role project_owner --workers $(P7_WORKERS) --resume --out artifacts

verify-replay: ## Two-replay action-log/evidence/state hash equality
	$(UV) run python scripts/verify_replay.py

phase7-chaos: ## Docker-only Phase 7 chaos drills (records not_run without Docker)
	bash scripts/phase7_chaos.sh

phase8-shadow: ## Assisted-mode shadow evidence against the deterministic fake WMS
	$(UV) run python scripts/phase8_assisted_shadow.py

runbook-drills: ## Phase 8 local runbook drills (Docker/managed drills not_run)
	bash scripts/runbook_drills.sh

demo-up: ## Build and start the turnkey demo; seed and player run automatically
	$(COMPOSE) up -d --build --wait

demo-down: ## Stop the demo
	$(COMPOSE) down --remove-orphans

demo-reset: ## Start a new demo run without deleting events or audit rows
	$(UV) run python scripts/demo_control.py reset $${IMMUNE_DEMO_SCENARIO:-demo_7day_a}

demo-status: ## Show demo scenario state
	$(UV) run python scripts/demo_control.py list

pilot-up: ## Start the pilot overlay (proxy is the only published port)
	bash scripts/pilot_tls_cert.sh
	$(COMPOSE) -f compose.yaml -f compose.pilot.yaml --profile pilot --profile ops up -d --build --wait

pilot-down: ## Stop the pilot overlay
	$(COMPOSE) -f compose.yaml -f compose.pilot.yaml --profile pilot --profile ops down --remove-orphans

demo-phase5: triage-eval ## Alias for the Phase 5 triage curve demo

demo-phase6: learning-eval ## Alias for the Phase 6 learning report demo

verify-phase0: lint typecheck test-imports test migrate-check test-db-invariants security compose-smoke ## Full Phase 0 gate
	@echo "Phase 0 verification complete."

verify-phase1: lint typecheck test-imports test migrate-check test-db-invariants security ## Phase 1 gate (Compose remains the Phase 0 skeleton)
	@echo "Phase 1 verification complete."

verify-phase2: lint typecheck test-imports test test-recovery test-perf migrate-check test-db-invariants security ## Phase 2 gate
	@echo "Phase 2 verification complete (Compose recorded separately when Docker is unavailable)."

verify-phase3: lint typecheck test-imports test test-eval test-eval-perf test-recovery test-perf migrate-check test-db-invariants security eval-demo ## Phase 3 gate
	@echo "Phase 3 verification complete (Compose recorded separately when Docker is unavailable)."

verify-phase4: lint typecheck test-imports test test-detection test-detection-perf test-eval test-recovery test-perf migrate-check test-db-invariants security detect-eval ## Phase 4 gate
	@echo "Phase 4 verification complete (Compose is verified separately)."

verify-phase5: lint typecheck test-imports test test-triage test-triage-perf test-eval test-recovery test-perf migrate-check test-db-invariants security triage-eval ## Phase 5 gate

verify-phase6: lint typecheck test-imports test test-learning test-learning-perf test-triage test-eval test-recovery test-perf migrate-check test-db-invariants security learning-eval ## Phase 6 gate
	@echo "Phase 6 verification complete (Compose is verified separately)."

verify-phase7: lint typecheck test-imports test test-phase7 test-phase7-chaos test-detection test-triage test-learning test-eval test-recovery test-perf migrate-check test-db-invariants security eval-scale-smoke verify-replay ## Phase 7 gate (holdout and Docker drills are separate)
	@echo "Phase 7 verification complete (detection holdout and Docker-only chaos are recorded separately)."

verify-improvements: lint typecheck test-imports test test-eval-diagnostics test-eval-invariants test-triage test-learning test-detection test-eval test-phase7 test-phase8 test-openapi test-wms test-security test-pilot test-demo migrate-check test-db-invariants security eval-diagnostics improvement-b4 improvement-d5 test-perf-budget verify-replay ## G1 local improvement gate (Docker/pilot/managed/WMS are separate)
	@echo "Improvement verification complete (Docker, managed PITR, real-site WMS and external anchor are separate)."

verify-phase8: lint typecheck test-imports test test-openapi test-ui test-wms test-pilot test-demo test-phase8 test-detection test-triage test-learning test-eval test-recovery test-perf migrate-check test-db-invariants security runbook-drills eval-demo verify-replay ## Phase 8 gate
	@echo "Phase 8 verification complete (Docker, managed PITR and real-site WMS drills are recorded separately)."

db-local-up: ## Start a throwaway local PostgreSQL and create immune_test
	bash scripts/pg_local.sh start

db-local-down: ## Stop the throwaway local PostgreSQL
	bash scripts/pg_local.sh stop

compose-up: ## Start the Compose skeleton
	$(COMPOSE) up -d --build --wait

compose-down: ## Stop the Compose skeleton
	$(COMPOSE) down -v --remove-orphans

compose-smoke: test-compose-config ## Start, probe and tear down the Compose skeleton
	bash scripts/compose_smoke.sh

clean: ## Remove caches
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
