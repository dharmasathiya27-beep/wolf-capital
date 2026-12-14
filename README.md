# Wolf Capital

A private, single-owner investment intelligence platform. It researches a configured global universe, screens it with documented deterministic strategies, builds a constrained monthly investment plan in GBP, re-optimises when your contribution changes, watches for new opportunities and deteriorating holdings, and records every recommendation in a permanent journal. **You approve every decision. Nothing executes trades, and nothing guarantees returns.**

Stack: FastAPI + Async PyMongo (MongoDB) + Polars/NumPy/DuckDB/Parquet + Dramatiq/Redis/APScheduler on the backend; Next.js + TypeScript + Tailwind on the frontend.

## What it does

- **Security master and Market Explorer**: exchange-qualified listings, provider mappings, five-tier eligibility (listed → research data → broker → account → your restrictions) and broker instrument imports.
- **Data**: Yahoo Finance / CoinGecko prices with provenance, ECB reference FX (Frankfurter), SEC EDGAR fundamentals (needs `SEC_USER_AGENT`), SEC news. Stale, synthetic or unsourced data is never used for recommendations.
- **Seven strategies** (Wealth Builder, Growth Engine, Turnaround, Emerging Growth, Undervalued Small-Cap, Moonshot, Crypto), each with separate opportunity, financial-strength, growth, valuation, risk and data-quality scores.
- **Monthly investment plan**: BUY / ACCUMULATE / HOLD / REDUCE / EXIT / WATCH / WAIT with GBP amounts, price and timestamp, thesis, valuation, risks, costs, broker eligibility, alternatives, portfolio impact and sensitivity. Every plan is checked by an independent constraint validator. When the evidence is insufficient, the plan holds cash.
- **Budget changes** trigger a fresh background assessment with an explanation of what changed; the UI shows the new plan only once the job completes.
- **Opportunity Radar and Risk Intelligence**: deduplicated alerts for newly eligible candidates (tested against your portfolio, including switching hysteresis), score and valuation moves, thesis deterioration and stale data.
- **Ledger, goals, journal, backtests**: exact Decimal transaction ledger (GBP/GBX/FX); goal scenarios that separate contributions from gains; horizon evaluation of every recommendation against benchmarks; walk-forward backtests without look-ahead.

Status of every feature, with executed evidence: [docs/FEATURE_STATUS.md](docs/FEATURE_STATUS.md). Audit and design: [PROJECT_AUDIT](docs/PROJECT_AUDIT.md), [TARGET_ARCHITECTURE](docs/TARGET_ARCHITECTURE.md), [IMPLEMENTATION_ROADMAP](docs/IMPLEMENTATION_ROADMAP.md), [calculations](docs/calculations.md), [deployment](docs/DEPLOYMENT.md).

## Run locally

Prerequisites: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 24 + npm, and either Docker or local MongoDB (as a replica set) and Redis.

```sh
uv sync --frozen --dev
uv run python scripts/setup_env.py      # creates .env and frontend/.env.local; never overwrites
npm --prefix frontend ci
```

### Option A — Docker Compose (full stack)

```sh
docker compose up --build -d     # first build takes a few minutes
docker compose ps                # mongo, redis and backend should be "healthy"
docker compose down              # stop (data is kept; never add -v unless you mean to delete it)
```

Log in at http://localhost:3000 with the password stored in `.initial-password`. Back up with `docker compose exec mongo mongodump --archive --gzip > backup-$(date +%F).gz`.

This starts MongoDB (single-node replica set), Redis, the API, a Dramatiq worker, one scheduler and the frontend, all bound to `127.0.0.1`. Open http://localhost:3000. The legacy PostgreSQL service is kept only for the one-off migration (`docker compose --profile legacy up postgres`, then `scripts/migrate_postgres_to_mongo.py`, which is a dry run by default).

### Option B — single process (no Redis)

With MongoDB running as a replica set:

```sh
JOB_BACKEND=inline uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
npm --prefix frontend run dev
```

`JOB_BACKEND=inline` runs jobs inside the API process after each request. It is intended for local use only; production uses Dramatiq workers.

### First run

1. Data pipeline → run `fx`, then `prices`, then `screening` (set `SEC_USER_AGENT="WolfCapital you@example.com"` and run `fundamentals` to enable stock strategies).
2. Monthly investment plan → **Run fresh assessment**. Review, then approve, modify or reject each item.
3. After you trade with your broker, record the actual transactions under My portfolio. Holdings change only through recorded transactions.

## Configuration

See `.env.example`. Key settings: `MONGODB_URI`, `REDIS_URL`, `JOB_BACKEND`, `API_TOKEN`, `SESSION_SECRET`, `OWNER_PASSWORD_HASH`, `MARKET_DATA_MODE` (`live`, or `fixture` for labelled synthetic data that can never produce recommendations), `SEC_USER_AGENT`, `FX_PROVIDER_URL`, schedules (`SCHEDULE_DAILY`, `SCHEDULE_SCREENING`, `SCHEDULE_RADAR`, `SCHEDULE_WEEKLY`, `SCHEDULE_MONTHLY`), and optional AI provider keys (AI is disabled by default; deterministic plans work without it).

Investment settings (budget, allocation, risk limits, broker profile, restrictions) are edited in the app or via `PATCH /api/settings`. Only you change them; the engines never do.

## API highlights

`/docs` lists every endpoint. Notable additions: `POST /api/plans` (queues an assessment), `GET /api/plans/latest`, `POST /api/plans/{id}/items/{item}/decision`, `GET /api/radar`, `GET|PATCH /api/alerts`, `POST /api/brokers/{broker}/instruments`, `GET /api/goals/intelligence`, `GET /api/journal`, `GET /api/backtests`, `GET /api/pipeline`, `POST /api/jobs/{id}/cancel`.

## Validation

```sh
uv run pytest                     # mocked providers; no live API calls
uv run ruff check . && uv run mypy backend/app
npm --prefix frontend run lint && npm --prefix frontend run typecheck && npm --prefix frontend test
npm --prefix frontend run build
WOLF_TEST_MONGODB_URI="mongodb://127.0.0.1:27017/?replicaSet=rs0" uv run pytest -m mongo   # disposable replica set only
```

## Security and data

Keep `.env`, `frontend/.env.local` and `.initial-password` private. Only the Next.js server holds the API token; the browser holds an HTTP-only session cookie. Back up MongoDB with `mongodump` to encrypted storage; transactions, plans, decisions and the journal are the irreplaceable data (see [deployment](docs/DEPLOYMENT.md)).

Scores are disclosed heuristics, not probabilities. Projections are scenarios under stated assumptions, not forecasts.
