# Wolf Capital — implementation roadmap

Ordered by the specification's priorities, adjusted for the audit findings. Status is maintained in `FEATURE_STATUS.md`; this file records intent and order.

## Stage A — restore a green baseline
1. Fix stale frontend proxy tests (session cookie).
2. Add an `inline` job backend so jobs run without Redis in local single-process mode and tests.

## Stage B — data prerequisites for the engines (P0 #1–#4)
1. ECB reference FX ingestion (Frankfurter) into `fx_rates` with provenance; daily job.
2. Screening strategies v2: required vs optional metrics, versioned definitions, GBP-converted market cap and turnover, ETF metadata from provider or owner reference data.
3. Financial-strength / growth / valuation checklists that respect business type.
4. Broker eligibility interfaces (five tiers, manual profile, instrument import).

## Stage C — P0 engines
1. Candidate builder with explicit rejection reasons.
2. Pure allocator + independent constraint validator.
3. Monthly plan builder: initial portfolio (no holdings), dynamic re-optimisation (holdings + new contribution), BUY / ACCUMULATE / HOLD / REDUCE / EXIT / WATCH / WAIT, alternatives, costs, eligibility, sensitivity, diff vs previous plan, journal entries.
4. Owner decisions: approve / reject / modify, never creating transactions.
5. Budget-change event → plan job; UI shows completion only when the job completes.
6. Opportunity Radar: screening history, new-opportunity / deterioration / valuation / stale alerts with deduplication and thresholds; research candidates with suitability tested by the allocator.

## Stage D — P1
1. Goal intelligence: ledger-based progress, conservative/base/optimistic, contribution growth, required contribution, inflation.
2. Journal horizon evaluation vs benchmarks.
3. Walk-forward backtest of screening rules with no look-ahead.
4. Remaining AI roles (Industry Analyst, Performance Reviewer).

## Stage E — frontend
Command Centre, Monthly Investment Plan (decisions, budget control with job progress, diff), Opportunity Radar, Risk Intelligence, Data Pipeline Monitoring; navigation updates.

## Stage F — operations
Compose with MongoDB replica set + Redis + worker + scheduler; deployment guide (Vercel / Render / Atlas / managed Redis) with costs; backup and recovery notes. No deployment executed.

## Explicitly deferred (P2)
Live broker API integrations, additional paid data providers, advanced optimisers, production deployment, DNS for oneforyou.cc.
