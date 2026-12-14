# Phase 1 verification record

Checks below were executed during implementation on 14 December 2026. They describe this development run, not a guarantee that external providers will always be reachable.

## Automated checks

| Check | Observed result |
| --- | --- |
| Backend pytest suite with PostgreSQL integration enabled | 42 passed, no warnings. |
| Ruff across the repository | Passed. |
| Strict mypy for `backend/app` | Passed, 28 source files. |
| Frontend ESLint and TypeScript checks | Passed. |
| Frontend production build | Passed. |
| Frontend proxy/format unit tests | 9 passed. |
| Python dependency vulnerability audit | No known vulnerabilities reported. |
| npm dependency vulnerability audit | Zero vulnerabilities reported. |
| Environment setup | Created missing private files with `0600` permissions; a second run preserved them. |
| Compose/CI configuration | YAML parsed; loopback bindings, PostgreSQL 16 configuration and readiness dependencies checked. |

The backend tests use mocked market providers. PostgreSQL integration tests use an isolated temporary schema, exercise Alembic upgrades and downgrades, verify decimal persistence, duplicate prevention and retained application data across API instances, then clean up. The exact integration command is `WOLF_TEST_DATABASE_URL=<disposable PostgreSQL URL> uv run pytest`; never publish a real credential in a report or committed script.

## Running API and live provider checks

The migrated FastAPI server was started against a temporary local PostgreSQL 16.2 database. The API smoke command checked `/health`, documentation, OpenAPI, dashboard, settings, goals, watchlist and search. Market smoke requests succeeded for Microsoft, Nvidia, Alphabet, Bitcoin, Ethereum and Vanguard S&P 500 UCITS ETF.

Observed one-month histories contained 21 Yahoo security observations for the checked equities/ETF and 30 CoinGecko observations for each cryptocurrency. Price currencies and provider attribution were preserved. Missing market capitalization for the tested ETF remained missing. These are observations from the run, not promised provider coverage or output counts for future dates.

## Browser workflow checks

An isolated Playwright installation and Chromium browser were installed under `/private/tmp`; no browser tooling was added to the repository's dependencies. The browser used the running production frontend, FastAPI and PostgreSQL with `MARKET_DATA_MODE=live`.

Thirteen workflow checks passed:

- Overview loaded the budget and both goals, with portfolio tracking explicitly unavailable.
- Microsoft, Nvidia, Alphabet, Bitcoin and Ethereum each returned supported search results and rendered historical price charts and accessible data tables.
- A three-month chart request rendered 90 observations and an interactive GBP tooltip.
- Watchlist add/remove persisted across a page reload.
- A budget edit persisted across a page reload.
- Goal amount, hypothetical balance and return edits persisted and changed the projected value.
- Five routes had no horizontal document overflow at desktop width 1440 or mobile width 390.
- Mobile navigation and the mobile Bitcoin chart worked.
- The checked workflows produced no browser runtime errors or failing application API responses.

Original budget, target allocations, goals and watchlist membership were restored and checked after mutations. Browser artifacts are temporary local files in `/private/tmp/wolf-qa`, including `report.json`, desktop screenshots and mobile screenshots. They may be removed by operating-system temporary-directory cleanup.

The verification frontend, backend and temporary PostgreSQL server were stopped after testing. Use the README commands to launch your own local instance.

After the final typography and standalone-startup changes, the production frontend was rebuilt and restarted. A further 19 route/layout checks passed across widths 320, 390, 768, 1024 and 1440, with no horizontal document overflow; desktop Microsoft and mobile Bitcoin charts rendered again. Body text measured 16px, and no browser runtime errors occurred. Refreshed artifacts use the `final-` filename prefix, with details in `final-layout-report.json`.

## Environmental limits

Docker was not installed in the execution environment. The Dockerfiles and Compose configuration were written and reviewed, but images were **not built or run** here. Container startup remains an independent check for a Docker-enabled machine.

The local host used Python 3.12 and Node.js 26. Compose and CI target Python 3.12 and Node.js 24. CI provisions PostgreSQL 16; the CI workflow itself has not been run on a remote GitHub runner during this session.

Live provider checks do not verify financial-statement accuracy, exchange execution prices, global market coverage, point-in-time fundamentals or suitability for investment decisions. Phase 1 does not implement transaction-based portfolio returns, Monte Carlo forecasts, AI research, backtesting or scheduled jobs. See [the roadmap](roadmap.md).
