# Wolf Capital — project audit (Level 3 upgrade baseline)

Audit date: 14 December 2026. Auditor: Claude Code taking over from the Codex-built V2.
This audit records what the code **actually does**, verified by reading the implementation and executing the test suites, not by the presence of files or routes. It supersedes nothing: `V2_ARCHITECTURE_AUDIT.md` (Codex's V1→V2 audit) is preserved as history.

## 1. Repository and working-tree state

- Git repository on `main` with **no commits**; every file is untracked. Nothing was staged, committed, discarded or reset during this audit.
- Private files present and git-ignored: `.env`, `frontend/.env.local`, `.initial-password` (owner-only permissions). Their values were not printed or copied.
- `.env` points at MongoDB and Redis instances. Neither `mongod`, `redis-server` nor Docker is installed on this machine, so the configured services are not running locally.
- `SEC_USER_AGENT` is not set, so the SEC EDGAR fundamentals and directory imports refuse to run (correct behaviour, but it blocks live fundamentals).
- `AI_PROVIDER=disabled`; no AI keys configured.

## 2. Executed baseline checks (before any change)

| Check | Command | Result |
| --- | --- | --- |
| Backend tests | `uv run pytest -q` | **86 passed, 2 skipped** (MongoDB replica-set and PostgreSQL integration tests skip: no services). |
| Lint | `uv run ruff check .` | Passed. |
| Types | `uv run mypy backend/app` | Passed (52 files, strict). |
| Frontend lint | `npm run lint` | 0 errors, 2 warnings (`window.location.assign` for internal navigation). |
| Frontend types | `npm run typecheck` | Passed. |
| Frontend tests | `npm test` | **5 failed** — `tests/proxy.test.ts` predates the session-cookie check in `lib/proxy.ts`; every proxied request now returns 401 before reaching the assertions. The proxy is correct, the tests are stale. |
| Docker / Compose | — | Not executable (Docker not installed). |

## 3. Architecture as implemented

- **Backend**: FastAPI, Python 3.12, uv. Persistence is behind a `Store` protocol (`backend/app/database/store.py`) implemented with **Async PyMongo** (`MongoStore`), Decimal128 money, UTC timestamps, indexes, replica-set transactions and TTL leases. Tests use an in-memory `MemoryStore` double.
- **Legacy**: SQLAlchemy models + one Alembic migration remain for the PostgreSQL → MongoDB migration script (`scripts/migrate_postgres_to_mongo.py`, dry-run by default). Correctly preserved.
- **Data providers**: yfinance (equities/ETFs), CoinGecko (crypto), SEC EDGAR companyfacts (US fundamentals), SEC RSS (news). Retries, rate limiting, provenance, fixtures isolated from live mode.
- **Analytics**: Polars indicators (SMA, RSI Wilder, MACD, momentum, volatility, drawdown, relative strength), Polars fundamental trends with point-in-time `available_at` filtering, DuckDB/Parquet lake, Decimal goal maths, NumPy GBM Monte Carlo.
- **Jobs**: Dramatiq actor + durable `job_executions` records + idempotency keys + leases; one APScheduler process guarded by a Redis lock.
- **Frontend**: Next.js 16 / React 19 / Tailwind 4 / shadcn primitives / Recharts / lightweight-charts. Session login (HMAC cookie) and a server-side proxy that holds the API token and allow-lists routes.
- **Pandas**: only inside the yfinance boundary (third-party frame converted immediately). No Dagster anywhere in code.

## 4. Feature verification

Legend: **Verified** = implemented and exercised by an executed test; **Unverified** = implemented, no executed evidence; **Partial**; **Missing**; **Broken**; **Unsuitable** = architecturally unsuitable.

| Area | Status | Evidence / defect found by reading the code |
| --- | --- | --- |
| Health, protected API, rate guard, owner login | Verified | `test_api.py`, `test_v2_api.py`. |
| Session-protected frontend proxy | Verified in code, **tests broken** | 5 stale proxy tests fail (see §2). |
| Async PyMongo store, Decimal128, transactions | Unverified against a real server | Integration test skipped; only the memory double is exercised. |
| PostgreSQL → MongoDB migration | Partial | Dry-run/apply script with tests on canonicalisation; no live run possible here. |
| Security master / Market Explorer | Partial | 18 seeded listings across US/UK/EU/India + crypto; paginated filtered search; SEC directory import (needs `SEC_USER_AGENT`). Exchange-qualified IDs exist. No ETF/LSE/NSE directory import, no five-tier eligibility model, no broker instrument mapping. |
| Broker eligibility | **Missing** | `broker_accessible` is a single nullable boolean that **no code path ever sets**. No fees/FX cost/fractional/minimum-order model. |
| FX rates | **Partial / blocking** | `fx_rates` is only populated from user-entered transaction FX. There is no FX ingestion, so USD/EUR/INR holdings cannot be valued and non-GBP market caps cannot be compared. |
| Market data ingestion | Verified (mocked) | Incremental 1mo/1y refresh, retries, cache, stale labelling, fixture isolation. Cross-provider conflict detection: field exists, never populated. |
| Fundamentals (SEC) | Verified (mocked) | US only, annual, point-in-time. Non-US companies have no fundamentals source. |
| Technical indicators | Verified | `test_polars_analytics.py`. |
| Strategy screeners | Partial | Seven documented checklists with opportunity/risk/data-quality scores. Defects: (a) **any** missing metric makes the asset `insufficient_data`; Wealth Builder requires `expense_ratio` and `holdings_count`, which **no provider supplies**, so ETFs can never be eligible; (b) `market_cap_gbp` is only set for GBP-quoted assets, so small-cap/emerging screens fail for every non-UK stock; (c) no financial-strength, growth, valuation or portfolio-suitability scores (suitability is hard-coded `None`); (d) strategies are not versioned. |
| **Initial portfolio construction** | **Broken (effectively missing)** | `services/planner.py` returns 100 % cash in every reachable case: it requires `asset.broker_accessible is True` (never set) and `verified_constraints.liquidity_sufficient/valuation_reviewed` (never produced by any screener). Without a portfolio it skips allocation entirely. At most one candidate per category; no alternatives, thesis, valuation, costs or eligibility fields. |
| Dynamic re-optimisation on budget change | **Missing** | Budget PATCH only saves the number. No re-plan, no plan diff, no event. |
| Monthly recommendation engine (BUY/ACCUMULATE/HOLD/REDUCE/EXIT/WATCH/WAIT) | **Missing** | Only cash/“category” suggestions. No action types, no approval/rejection/modification. |
| Risk constraints | Partial | Position/sector/speculative/cash limits exist inside the planner loop but there is no independent validator, no crypto/liquidity/data-quality/turnover limits, and the speculative limit (10 %) silently conflicts with the 20 % multibagger target. |
| Continuous Opportunity Radar / alerts | **Missing** | No change detection, no alerts collection usage, no deterioration review. |
| Transaction ledger | Verified (memory double) | Exact Decimal average cost, GBX, FX, splits, idempotency, no shorting, negative-cash guard. TWR/MWR, benchmark-relative return, historical valuation series: missing. |
| Recommendation ≠ transaction separation | Partial | Separate collections, but no approval workflow exists to test. |
| Financial goals | Partial | Deterministic Decimal projection + seeded Monte Carlo with inflation. Uses a hypothetical opening balance, not the ledger; no conservative/base/optimistic set, no contribution-growth scenario. |
| Decision journal | Partial | Written only by AI research; recommendations are never journaled; no horizon evaluation or benchmark comparison. |
| AI research | Verified (mocked) | Provider-independent clients, Pydantic validation, evidence-ID checks, numeric-claim rejection, budgets, caching, graceful no-credential path. Five roles (spec asks for seven: Industry Analyst and Performance Reviewer missing). |
| Background jobs | Verified (mocked) | Durable idempotent records; requires Redis even for local use — without Redis every queued job returns 503. |
| Backtesting | **Missing** | No walk-forward engine. |
| Docker Compose | **Unsuitable / stale** | Still starts PostgreSQL + Alembic; no MongoDB, Redis, worker or scheduler although the application no longer uses PostgreSQL at runtime. |
| CI | Unverified | Workflow present; never run remotely. |
| Frontend pages | Partial | 13 routes. Missing: Opportunity Radar, Turnaround Hunter, Risk Intelligence, Strategy Backtesting, Data Pipeline Monitoring, a real Goal Simulator page. The planner page renders cash-only proposals. |

## 5. Gap analysis against the Level 3 specification

The foundations (storage boundary, providers, indicators, ledger, jobs, AI guardrails) are sound and worth preserving. The **product core** — the four P0 engines that turn research into an actionable, constrained, explainable plan — is absent or non-functional:

1. No path produces a non-cash recommendation, so the platform cannot answer “what should I invest in next?”.
2. Three data gaps make the screeners structurally unable to mark key asset classes eligible: ETF metadata, FX conversion, and missing-metric handling.
3. Broker eligibility is unmodelled, so “can I actually buy this?” is unknowable.
4. Nothing reacts to change: budget changes, new eligible candidates and deteriorating holdings produce no work and no alerts.
5. Recommendations are not journaled, so research quality cannot be measured.

## 6. Decisions taken from this audit

- Preserve the Store abstraction, providers, analytics, ledger, job model and AI guardrails.
- Replace the planner with a pure, deterministic, independently validated allocation engine plus a persistence layer (see `TARGET_ARCHITECTURE.md`).
- Version the screening strategies (v2): distinguish required from optional metrics; missing optional metrics reduce data quality but never count as passes or zeros.
- Add ECB reference FX ingestion (free, keyless, official source) so non-GBP evidence becomes usable.
- Add an `inline` job backend for single-process local development and tests; production keeps Dramatiq + Redis.
- Fix the stale frontend tests rather than weaken the proxy.
- Replace the stale Compose file with MongoDB (replica set), Redis, API, worker, scheduler and frontend.
