# Phase 1 implementation handoff

Implemented in the existing Wolf Capital repository on 14 December 2026. No new Git repository or commits were created. The original `main.py` starter is preserved. Python was moved from the original 3.9 pin to 3.12; dependencies are managed and locked with uv.

## Delivered behavior

- Next.js dashboard with five usable routes: overview, market explorer, watchlist, financial goals and settings.
- Catalog search for 12 supported assets including Microsoft, Nvidia, Alphabet, Bitcoin and Ethereum; actual Yahoo/CoinGecko retrieval, interactive price histories, metrics where available, attribution and timestamps.
- PostgreSQL persistence for watchlist membership, monthly budget, target allocations, configurable goals, cached snapshots and deduplicated historical observations. Alembic migration up/down tested.
- Default £400 budget and the two requested £10,000/2028 and £100,000/2031 goals. Deterministic GBP scenarios with documented contributions, assumed returns and hypothetical opening balances.
- Server-only bearer authentication, validated input, explicit live/fixture modes, bounded provider operations, retries, rate limiting, stale-cache disclosure and GBX conversion conventions.
- Compose, secure environment generation, CI configuration, mocked tests, a PostgreSQL integration test, and explicit API smoke checks.

## Verification and commands

Executed successfully: `uv sync`, Alembic upgrade/downgrade, backend/API startup, `ruff check .`, strict `mypy backend/app`, and `pytest` with `WOLF_TEST_DATABASE_URL` set to the isolated local PostgreSQL server. The final backend suite passed **42 tests with no warnings** against PostgreSQL 16.2.

Frontend commands include clean `npm ci`, `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`. Detailed final frontend and browser results are in [the verification record](verification.md), along with live API retrieval and vulnerability-audit evidence. `scripts/smoke.py --markets` exercised the running API and six supported assets. Normal unit tests do not call external providers.

Both local servers and the temporary database were launched for verification and stopped after the checks. Environment files were generated with owner-only permissions and remain ignored. No provider secrets or API tokens are included in source files.

## Limitations and next phase

Docker is unavailable on this machine: Compose YAML and Dockerfiles were reviewed, but container images were not built or run. Use the [README launch commands](../README.md) on a Docker-enabled machine, or configure an existing PostgreSQL server and use the local development commands.

This is a single-user local application. Public deployment still requires user login/session authentication and deployment-specific security. Search covers the catalog; metrics may be absent; provider data may be delayed. Requested-period history downloads are cached but are not yet incremental upstream updates. Third-party library deprecation warnings may appear during live Yahoo retrieval.

Transaction-led portfolio accounting, screeners, recommendations, Monte Carlo simulation, AI providers/reports, news, backtesting and Dagster remain later phases. AI cannot be enabled just by entering credentials in this release. Phase 2 should add deterministic analytics and reproducible screening with explicit evidence and missing-data handling; see [the roadmap](roadmap.md).

## Files

Existing files updated: `.gitignore`, `.python-version`, `pyproject.toml`, `README.md`.

New source, configuration, tests and documentation:

- `.dockerignore`
- `.env.example`
- `.github/workflows/ci.yml`
- `alembic.ini`
- `backend/Dockerfile`
- `backend/__init__.py`
- `backend/app/__init__.py`
- `backend/app/analytics/__init__.py`
- `backend/app/analytics/currency.py`
- `backend/app/analytics/goals.py`
- `backend/app/api/__init__.py`
- `backend/app/api/routes.py`
- `backend/app/core/__init__.py`
- `backend/app/core/config.py`
- `backend/app/database/__init__.py`
- `backend/app/database/session.py`
- `backend/app/integrations/__init__.py`
- `backend/app/integrations/base.py`
- `backend/app/integrations/catalog.py`
- `backend/app/integrations/coingecko.py`
- `backend/app/integrations/fixtures.py`
- `backend/app/integrations/schemas.py`
- `backend/app/integrations/service.py`
- `backend/app/integrations/yahoo.py`
- `backend/app/main.py`
- `backend/app/models/__init__.py`
- `backend/app/models/entities.py`
- `backend/app/repositories/__init__.py`
- `backend/app/repositories/bootstrap.py`
- `backend/app/schemas/__init__.py`
- `backend/app/schemas/market.py`
- `backend/app/schemas/planning.py`
- `backend/app/services/__init__.py`
- `backend/app/services/market.py`
- `backend/migrations/env.py`
- `backend/migrations/script.py.mako`
- `backend/migrations/versions/0001_foundation.py`
- `backend/tests/conftest.py`
- `backend/tests/test_api.py`
- `backend/tests/test_finance.py`
- `backend/tests/test_postgres.py`
- `backend/tests/test_providers.py`
- `docker-compose.yml`
- `docs/architecture.md`
- `docs/calculations.md`
- `docs/operations.md`
- `docs/phase-1-report.md`
- `docs/providers.md`
- `docs/roadmap.md`
- `docs/verification.md`
- `frontend/.dockerignore`
- `frontend/.prettierignore`
- `frontend/Dockerfile`
- `frontend/app/api/[...path]/route.ts`
- `frontend/app/globals.css`
- `frontend/app/goals/page.tsx`
- `frontend/app/layout.tsx`
- `frontend/app/markets/page.tsx`
- `frontend/app/not-found.tsx`
- `frontend/app/page.tsx`
- `frontend/app/settings/page.tsx`
- `frontend/app/watchlist/page.tsx`
- `frontend/components/goal-card.tsx`
- `frontend/components/price-chart.tsx`
- `frontend/components/shell.tsx`
- `frontend/components/ui.tsx`
- `frontend/eslint.config.mjs`
- `frontend/hooks/use-api.ts`
- `frontend/lib/api.ts`
- `frontend/lib/format.ts`
- `frontend/lib/proxy.ts`
- `frontend/next-env.d.ts`
- `frontend/next.config.ts`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/postcss.config.mjs`
- `frontend/scripts/start.mjs`
- `frontend/tests/format.test.ts`
- `frontend/tests/proxy.test.ts`
- `frontend/tsconfig.json`
- `frontend/types/api.ts`
- `scripts/check.sh`
- `scripts/setup_env.py`
- `scripts/smoke.py`
- `uv.lock`
