# Wolf Capital — feature status

Updated after each implementation stage. "Verified" means exercised by a test or run that was **actually executed** in this session; results are quoted, not assumed.

Legend: ✅ verified · 🟡 implemented, unverified or partial · ❌ missing · ⛔ blocked (credentials/infrastructure)

## P0 — essential investment intelligence

| # | Feature | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Global Security Master | 🟡 | 18 seeded listings (US/UK/NL/DE/IN + crypto), exchange-qualified IDs, SEC directory import (⛔ needs `SEC_USER_AGENT`), paginated filtered explorer. Fund metadata fields added. No LSE/NSE/ETF directory feed yet. |
| 1a | Five-tier eligibility + broker interface | ✅ | `engine/eligibility.py`; broker instrument import API (`POST /api/brokers/{id}/instruments`); scope presets for Trading 212 / InvestEngine / Freetrade; tested via plan scenarios. |
| 2 | Multi-source data collection | 🟡 | Yahoo/CoinGecko prices ✅ (live smoke run: 18/18 snapshots); **ECB FX via Frankfurter ✅ new** (live: USD/EUR/INR stored); SEC fundamentals extended (gross margin, diluted shares, long-term debt → dilution, debt growth, cash runway) — ⛔ live use needs `SEC_USER_AGENT`. |
| 3 | Quantitative analytics | ✅ | Polars indicators (existing), GBP-converted market cap and turnover (new), financial-strength / growth / valuation checklists aware of business type (new). |
| 4 | Screening and ranking (strategies v2) | ✅ | Required vs optional metrics, gate rules, ≥60 % observable weight, version + rules hash, asset-class-calibrated risk checks, screening history. |
| 5 | Initial Portfolio Construction | ✅ | `engine/allocator.py`, `engine/plans.py`; scenario test `test_initial_400_plan_is_research_backed_constrained_and_complete`; live smoke run produced a validated plan from real prices. |
| 6 | Dynamic optimisation (budget change) | ✅ | Settings PATCH → preference history → `plan` job → fresh assessment; `test_budget_increase_triggers_fresh_assessment_through_a_job` (400 → 800, not a doubled copy, change explanations). |
| 7 | Monthly recommendation engine | ✅ | BUY/ACCUMULATE/HOLD/REDUCE/EXIT/WATCH/WAIT with all required fields, alternatives, costs, eligibility, sensitivity, goal impact; approve/reject/modify with re-validation. |
| 8 | Continuous Opportunity Radar | ✅ | `engine/radar.py`: new opportunity, score improvement, risk increase, valuation change, thesis deterioration, stale data; allocator-tested suitability; weekly dedup; thresholds. |
| 9 | Portfolio risk constraints | ✅ | Independent validator `engine/constraints.py`; 300 randomised scenarios always validate; handcrafted breaches rejected. |
| 10 | Transaction ledger | 🟡 | Exact Decimal ledger ✅, **verified on a real MongoDB replica set** (multi-document transactions, Decimal128). TWR/MWR, benchmark-relative return and ledger drawdown still missing. |

## P1 / P2

| Feature | Status | Notes |
| --- | --- | --- |
| AI research roles | 🟡 | 5 existing roles verified with mocks; Industry Analyst and Performance Reviewer not added. AI disabled → deterministic plans still produced ✅. |
| Multibagger / Turnaround / Moonshot hunters | ✅ | Separate strategies with gates; moonshot capped by the speculative limit. |
| Financial goal intelligence | ✅ | Ledger-based progress, contributions vs gains, conservative/base/optimistic, contribution growth, required contribution, inflation; Monte Carlo (existing). |
| Decision journal | ✅ | Every BUY/ACCUMULATE/REDUCE/EXIT/WATCH recommendation journaled; 1m/3m/6m/1y point-in-time evaluation vs benchmark; failures kept; hit-rate summary. |
| Alerts | ✅ | `GET /api/radar`, `GET/PATCH /api/alerts`. |
| Backtesting | ✅ | Walk-forward, price-only, no look-ahead (tested by shocking future prices); fundamental strategies flagged untestable; results versioned by rules hash. |
| Jobs | ✅ | `fx`, `plan`, `radar` kinds; `inline` backend for single-process use; cancellation; staggered schedules. |
| Frontend for new engines | ✅ | Command centre, Monthly plan (decisions, budget control with job progress, diff, history), Opportunity radar, Risk intelligence, Data pipeline, Turnaround hunter, Strategy backtesting, Journal horizons. Browser-verified (see Stage E). Playwright suite not committed. |
| Compose / deployment docs | ✅ / 🟡 | Compose **verified on Docker Desktop 29.10** (14 Dec 2026): all six services up, MongoDB replica set + Redis healthy, jobs executed by the Dramatiq worker, duplicate scheduler refused by the Redis lease. Deployment guide prepared; nothing deployed. |

## Stage log

### Stage A — baseline repair
- Files: `frontend/tests/proxy.test.ts`, `backend/app/jobs/runner.py` (new), `jobs/worker.py`, `jobs/service.py`, `core/config.py`, `api/dispatch.py` (new).
- Decisions: proxy unchanged; tests now sign a real session. Job executor shared by Dramatiq and an inline backend (`JOB_BACKEND=inline`).
- Results: frontend `npm test` → **10 passed, 0 failed** (was 5 failing).

### Stage B/C — engines
- New: `backend/app/engine/{eligibility,scoring,allocator,constraints,candidates,thesis,plans,radar}.py`, `integrations/fx.py`, tests `test_allocator.py`, `test_engine_scenarios.py`, `engine_fixtures.py` (labelled TEST FIXTURES).
- Modified: `screeners/__init__.py` (v2), `analytics/fundamentals.py`, `integrations/sec.py`, `integrations/catalog.py`, `schemas/planning.py`, `services/workflows.py`, `api/intelligence.py`, `api/routes.py`, `jobs/scheduler.py`, tests updated for the new API.
- `backend/app/services/planner.py` is superseded and no longer imported. Deleting it was not permitted in this session; it is left in place for the owner to remove.
- Commands and results (executed):
  - `uv run pytest -q` → **102 passed, 2 skipped** (MongoDB/PostgreSQL integration tests need services).
  - `uv run ruff check backend` → passed; `uv run mypy backend/app` → no issues in 64 files.
  - Live smoke run (`scratchpad/live_smoke.py`, in-memory store, public APIs): FX 3 rates, prices 18/18, 126 screening results, validated plan buying two GBP ETFs at live prices; stocks retained as cash (no fundamentals without `SEC_USER_AGENT`); crypto eligible but its £20 month-1 budget is below the fee-efficient minimum.
- Defects found and fixed during the stage: small-cap screen accepted a £40bn company (gates added); moonshot data quality zeroed by its category warning; equity risk thresholds blocked all crypto; methodology string missing its f-prefix.

### Stage D — P1 intelligence
- New: `engine/journal.py`, `engine/backtest.py`, `analytics/goal_intelligence.py`; Yahoo sector/industry enrichment (fills gaps only, with source); endpoints `/api/journal` (horizons), `/api/goals/intelligence`, `/api/backtests`, job kind `backtest`.
- Tests: `test_intelligence_p1.py`, `test_backtest.py`, `test_mongo_engine.py`.

### Stage E — frontend and end-to-end verification
- New pages: `/radar`, `/risk`, `/pipeline`, `/turnaround`, `/backtests`; rewritten `/planner`, `/journal`; Command Centre panels on `/`; components `plan-view`, `budget-control`, `alert-card`, `command-centre`; proxy allow-list extended (+ test).
- Real MongoDB 8 replica set (mongodb-memory-server, scratchpad only) + uvicorn + Next dev server with throwaway credentials and a separate database — the owner's `.env`, secrets and database were not used.
- Live pipeline over HTTP: ECB FX 3 rates; prices 18/18; 126 screening results; radar 4 alerts; plan v1 validated (VUSA.L £99, VWRL.L £99, £200 cash because stocks lack fundamentals without `SEC_USER_AGENT`).
- Live backtests: wealth builder 9 periods (7 in cash: 200-observation gate on 1 year of stored history), −6.3 % total, checked against raw closes; growth correctly flagged untestable.
- Browser (Playwright + Chromium): 8 pages rendered; approval recorded and marked "not executed"; £400→£800 budget change displayed as pending until the job completed, then the new plan and change explanation rendered; mobile 390 px overflow found on table pages and fixed (re-checked: none). One 404 on `/login` not present in server logs (likely missing favicon, pre-existing).

### Final executed results (14 Dec 2026)
- `uv run pytest` with `WOLF_TEST_MONGODB_URI` → **110 passed, 1 skipped** (legacy PostgreSQL). Without the variable: 108 passed, 3 skipped.
- `ruff check .` passed; `ruff format --check backend` clean; `mypy backend/app` → no issues in 67 files.
- Frontend: lint 0 errors (2 pre-existing warnings); typecheck passed; `npm test` **11 passed**; `npm run build` succeeded (22 routes).

### Stage F — Docker first run
- Fixed a pre-existing image defect: `uv run` as the non-root user could not open the root-owned `/tmp/uv-cache`, so the API, worker and scheduler crash-looped. The image now removes the build cache and runs `/app/.venv/bin` directly; Compose commands updated.
- Executed: `docker compose up --build -d` → all services running; `/health` → MongoDB connected; login page 200; via the worker: fx (3 rates), prices (18/18), screening (126), radar (4 alerts), plan v1 validated (VUSA.L £99, VWRL.L £99, £200 cash); `docker compose run scheduler` → "A scheduler already owns the lease".

## Known limitations (current)
- `SEC_USER_AGENT` is unset, so live stock strategies have no fundamentals and stocks stay in cash. Set it to enable them.
- Universe is 18 seeded listings plus SEC directory import; no LSE/NSE/ETF directory feeds, no ETF expense-ratio provider (owner-entered fund metadata is supported).
- Parquet lake writes locally; object storage for deployment is not implemented.
- Industry Analyst and Performance Reviewer AI roles not added.
- `backend/app/services/planner.py` is unused and can be deleted; `frontend/AGENTS.md` was generated by `next dev` during verification and can be deleted or kept.
- Sector data is not supplied by any provider yet: stocks without a sector share one "Unclassified" bucket under the sector limit (conservative).
- Fund overlap between ETFs is not measured.
- Fractional dealing is assumed until the owner sets a broker profile.
- Default dealing fee remains the owner's existing £1.00 setting; combined with the 3 % fee cap this sets a £33.34 minimum position.
