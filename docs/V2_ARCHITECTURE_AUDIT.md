# Wolf Capital V2 architecture audit

Audit date: 14 December 2026. This records the V1 baseline **before** V2 changes. Later stage results belong in `V2_IMPLEMENTATION_REPORT.md`.

## Preservation and scope

The existing Git repository has no commits and all V1 source is uncommitted. No files were discarded, staged or committed. A source-only preservation archive was created at `/private/tmp/wolf-v1-before-v2-20261214.tar.gz`; secrets, Git metadata, dependencies and generated caches were excluded. Existing PostgreSQL data and all Alembic migrations must remain available. V2 is local development only: no production deployment, public website replacement, DNS change or financial transaction is authorized.

## Inspected architecture

Python 3.12, uv and FastAPI provide a single-user backend. Six SQLAlchemy application tables and one Alembic migration use PostgreSQL. Synchronous sessions are opened in HTTP dependencies. Next.js App Router, TypeScript, Tailwind, custom dark CSS and Recharts provide five working routes. The server proxy adds a shared backend bearer token. There is no user login or session boundary. Compose configures PostgreSQL, backend and frontend; CI configures Python/Node tests. Neither Docker execution nor remote CI was previously verified. No existing Vercel, Atlas, Redis, domain or `oneforyou.cc` deployment configuration was found.

Market adapters use yfinance and CoinGecko behind validated Pydantic snapshots. They provide bounded retries, rate limiting, source/observation/retrieval timestamps, missing values, live-provider fallback and separately labelled fixtures. Yahoo's adapter owns the only application Pandas processing: sorting and iterating its third-party DataFrame plus Timestamp conversions. NumPy has no V1 application imports. Dagster is not installed or imported: only documentation proposes it. There is no working Dagster workflow to preserve.

The goal engine uses exact Decimal monthly scenarios but imports a SQLAlchemy entity. It counts future month-end contributions and documents its full-model-month approximation. Inflation, actual contribution tracking and Monte Carlo are absent. Actual portfolio tracking is explicitly unavailable; no holdings or investment returns are fabricated.

## Feature inventory

| Feature | Status | Evidence / limitation |
| --- | --- | --- |
| FastAPI health, docs, protected API | Implemented and verified | Current API tests pass; token remains server-only. |
| Five frontend routes | Implemented and verified | Current lint, TypeScript and nine tests pass; prior browser evidence retained. |
| Yahoo and CoinGecko adapters | Implemented and verified | Mocked tests pass; earlier live checks documented separately. |
| Provider validation, provenance, cache, explicit fixtures | Implemented and verified | Failure, timeout, missing-data and mode-isolation regressions. |
| Watchlist, budget, allocations, goal CRUD | Implemented and verified | API tests and actual PostgreSQL restart/persistence test. |
| GBP/GBX conversion and deterministic goal maths | Implemented and verified | Financial edge-case tests; hypothetical rather than ledger balances. |
| Compose and GitHub CI | Implemented but unverified | Configurations reviewed; Docker unavailable; remote CI not executed. |
| Global Market Explorer | Partially implemented | Twelve-asset catalog, no exchange/country/sector filters or pagination. |
| Financial goals | Partially implemented | Constant-contribution scenarios only; no inflation/Monte Carlo/contribution ledger. |
| Application security | Partially implemented | Backend shared token; frontend authority currently available to anyone reaching it. |
| Settings | Partially implemented | Budget UI; allocations editable through API; no risk/provider/scheduler configuration. |
| Global Security Master | Missing | No MIC/ISIN/listing status/completeness/provider identifier ingestion. |
| Polars, DuckDB, Parquet | Missing | No analytical storage or indicator processing. |
| Portfolio ledger, FX history, corporate actions | Missing | No purchases/sales, holdings, basis or realised/unrealised P&L. |
| Strategy-specific screeners/recommendation engine | Missing | No investment scores, screens or purchase suggestions. |
| AI providers, five research roles, decision journal | Missing | AI explicitly disabled; no generated research. |
| News/fundamentals ingestion, background workers | Missing | No queue, schedules, execution history or active official-filing integration. |
| Login, secure sessions, request rate limiting | Missing | Required before deployment readiness. |
| TradingView Lightweight Charts, shadcn/ui, Playwright suite | Missing | Recharts prices, custom components, temporary browser tooling only. |
| Proven broken implemented features | Broken: none identified | Existing executed baseline checks pass. Missing features are not classified as broken. |

## Executed baseline before architectural changes

- Backend unchanged: **42 tests passed**, including the actual PostgreSQL integration; no warnings.
- Ruff across repository: passed. Strict mypy: passed across 28 backend application files.
- Frontend: lint and TypeScript passed; **9 tests passed**. No baseline frontend rebuild was needed.
- Earlier V1 browser verification (not rerun for this audit): 13 workflows and 19 layout checks. Keep this distinct from newly executed checks.

PostgreSQL was inspected with a read-only transaction on the existing temporary development server, version 16.2. Counts: assets 12; app_settings 1; financial_goals 2; watchlist 0; market_snapshots 7; historical_prices 204. Snapshots are live, covering six assets. Source/mode/currency/date provenance is present. Monetary settings use NUMERIC(18,2), annual returns NUMERIC(8,6), prices NUMERIC(28,10), volume NUMERIC(28,0), and timezone-aware timestamps. Three foreign keys reference assets. Snapshot uniqueness is asset/period/mode; historical uniqueness is asset/date/source/mode. Ticker is globally unique in V1, which is unsuitable for multiple exchanges.

## Migration design and risks

1. Introduce an async repository boundary backed by **Async PyMongo**, with Decimal128 encoding, UTC timestamps, schema version and indexes. Preserve legacy numeric goal IDs and existing stable asset IDs. New securities use exchange/provider-qualified IDs, not ticker alone. Retain SQL models/migrations only for the legacy import utility and its optional dependencies.
2. Build an explicit read-only PostgreSQL exporter/importer. Dry-run by default; deterministic document IDs; compare exact canonical records and counts; write only to MongoDB with an explicit apply flag. Never truncate either database or silently overwrite divergent MongoDB data. Record migration provenance and retain rollback by keeping PostgreSQL unchanged.
3. Use a replica set for atomic multi-document ledger operations. Store source transactions as the authoritative holding record. Decimal money and recorded transaction FX remain exact; derived statistical analytics may use floating point with labelled assumptions.
4. Convert yfinance's returned frame immediately at the provider boundary, then use Polars expressions for application processing. Remove the direct Pandas dependency after verifying equivalent snapshots. Pandas may remain solely as yfinance's internal dependency. Replace obsolete target-architecture Dagster references with Dramatiq, Redis and a single APScheduler instance.
5. Preserve old API behavior while adding paginated search and new routes. Coordinate frontend filter parameters, typed responses, numeric goal IDs and session authentication. Do not expose queued scans as synchronous HTTP work or claim complete market coverage.
6. Make data ingestion jobs idempotent; persist execution history, retries and provider failures. Parquet is a derived analytical store with source/mode isolation; benchmark filtered DuckDB queries before claiming a benefit. MongoDB remains authoritative application storage.
7. Add deterministic strategy-specific scores before AI. AI receives only bounded, validated research evidence; no complete private portfolio is sent. Validate outputs and evidence references, preserve uncertainty, cap requests and cache by evidence/provider/model. Missing credentials must leave deterministic features usable.
8. Add session login before private frontend access, retain server-only service credentials, and prepare deployment templates without changing existing hosting.

## Implementation sequence

Stage 2 preserves working behavior while introducing MongoDB, Polars and workers. Stage 3 adds the security master, incremental ingestion and actual coverage. Stage 4 exposes documented independent research strategies. Stage 5 adds bounded provider-independent research and journal persistence. Stage 6 adds exact transaction accounting, constrained monthly plans and stochastic goal scenarios. Stage 7 verifies security, numerical behavior, migrations, browser workflows and deployment preparation. Each stage must report executed checks and remaining limits; no external-provider or production success is implied by mocked tests.

## Primary references consulted

- [Async PyMongo migration and event-loop ownership](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/reference/migration/).
- [Polars DataFrame boundary conversion](https://docs.pola.rs/api/python/stable/reference/api/polars.from_pandas.html), [lazy Parquet](https://docs.pola.rs/user-guide/io/parquet/).
- [Dramatiq Redis processing](https://redis.io/docs/latest/integrate/dramatiq/).
- [TradingView Lightweight Charts v5 API and attribution](https://tradingview.github.io/lightweight-charts/docs/5.0).
- [OpenAI structured output and business-rule validation](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses).
