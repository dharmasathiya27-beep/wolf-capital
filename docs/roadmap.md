# Delivery roadmap

The requested platform is delivered incrementally. This repository establishes Phase 1; future items below are planned work, not enabled features.

| Phase | Scope | Completion evidence |
| --- | --- | --- |
| 1: Foundation | FastAPI, Next.js, PostgreSQL migrations, configuration, live/fixture market adapters, search, charts, metrics, persistent watchlist, budget and simple goal scenarios, Compose and tests. | Successful local startup, database migration/persistence checks, provider retrieval, API tests, lint/type checks and production frontend build. Actual test execution is reported by the development run. |
| 2: Investment intelligence | Broader configurable universe, quality/coverage tracking, fundamentals, technical indicators, ETF comparisons, growth and four independent multibagger screeners, separate opportunity/risk/data-quality scores. | Reproducible scores with documented formulas and missing-data treatment; inspectable frontend evidence. |
| 3: Portfolio management | Transaction ledger, cash movements, fees, dividends, corrections, splits, historical FX, GBP/GBX accounting, cost basis, realized/unrealized P&L, TWR/MWR, allocations and monthly planning. | Reconciled ledger cases and corporate actions, tested financial calculations, user-entered transactions driving holdings and user-approved plans. |
| 4: AI intelligence | Provider-independent OpenAI, Gemini, OpenRouter and Ollama clients, structured reports, validated evidence, news research and report history. | Validated outputs, sources and missing evidence, injection-resistant external content handling, privacy controls and graceful operation without AI credentials. |
| 5: Advanced research | Point-in-time backtests, benchmarks/costs, Monte Carlo goals, advanced risk analysis, Dagster jobs and safe failure handling. | Reproducible results, disclosed data limits, documented stochastic assumptions, idempotent jobs with retry/execution records. |

## Next useful increments

1. Expand and version the asset universe with exchange, currency, delisting and coverage metadata.
2. Add tested deterministic indicators and explainable screening rules before investment ranking.
3. Implement the transaction ledger and historical FX before presenting actual portfolio returns.
4. Add contribution schedules, inflation, fees and stochastic assumptions to the goal engine.
5. Introduce AI only after source provenance and deterministic research outputs are available.

SEC EDGAR, FRED, Alpha Vantage, Financial Modeling Prep and financial news are proposed provider additions. Their interfaces should honor provider licensing and authentication. A future Rolls-Royce turnaround case study must use information available at the historical decision date and disclose any point-in-time data gaps. One historical success must not be used to imply a strategy's predictive validity.

Automatic brokerage execution is outside this roadmap. It requires a separate explicit design and authorization process.
