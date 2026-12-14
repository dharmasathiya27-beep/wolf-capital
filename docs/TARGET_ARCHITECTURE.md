# Wolf Capital — target architecture

Wolf Capital is a single-owner investment intelligence platform. The research and portfolio engines are the product; the website is how the owner inspects, approves and records decisions. **Nothing executes trades.**

## Stack (approved)

| Concern | Choice | Status |
| --- | --- | --- |
| API | FastAPI, Pydantic v2, Python 3.12, uv | In place |
| Application database | MongoDB via Async PyMongo (replica set for ledger transactions) | In place |
| Analytical history | Parquet files queried by DuckDB / Polars lazy scans | In place (prices) |
| Numerical work | Polars, NumPy, SciPy (no Pandas in application code) | In place |
| Jobs | Dramatiq workers on Redis; one APScheduler process under a Redis lock; `inline` backend for local single-process use | Extended |
| AI | Provider-independent OpenAI / Claude / Gemini clients, Pydantic-validated, evidence-bound | In place |
| Frontend | Next.js + TypeScript, Tailwind, shadcn/ui, Lightweight Charts (prices), Recharts (dashboards) | In place |
| Tests | pytest (mocked providers, memory store), node:test, Playwright (planned) | In place |

## Research → recommendation pipeline

```
 Security master ──► staged data collection ──► deterministic analytics ──► strategy screeners (v2)
  (assets, MIC,        1 discovery                Polars indicators          7 independent checklists
   provider ids,       2 light screen (prices)    point-in-time fundamentals  separate scores:
   broker mapping)     3 detail (fundamentals)    ECB FX                      opportunity, financial strength,
                       4 deep research (AI)                                   growth, valuation, risk, data quality
                                                                                        │
                                                                                        ▼
   Opportunity Radar ◄── screening history ◄─────────────────────────────── candidate builder (engine/candidates.py)
   (alerts, research                                                          gates: live mode, freshness, liquidity,
    candidates)                                                               data quality, broker eligibility,
        │                                                                     owner restrictions
        ▼                                                                               │
   Monthly plan job ◄── budget change / monthly schedule / manual                         ▼
        │                                                            allocator (engine/allocator.py) — PURE FUNCTION
        │                                                            category gaps → contribution-first rebalancing,
        │                                                            incumbent hysteresis, position / sector /
        │                                                            speculative / crypto / cash / turnover caps,
        │                                                            broker fees, FX costs, minimum orders
        ▼                                                                               │
   plan persistence (engine/plans.py) ◄──────────── independent validator (engine/constraints.py)
   versioned plans, per-item recommendations,        rejects any breach; the allocator's output must pass it
   diff vs previous plan, sensitivity scenarios,
   decision journal entries, owner decisions
```

### Responsibilities

- **Deterministic code** computes every number: indicators, scores, weights, GBP amounts, fees, cash, constraint checks, projections.
- **AI** (optional) writes research synthesis and challenges theses using only supplied evidence IDs. It never sets weights or amounts. If unavailable, plans are still produced with deterministic thesis text built from passed screening rules.
- **The owner** approves, rejects or modifies each recommendation. Approval writes a decision record and a journal update; it **never** writes a transaction. Holdings change only through recorded or imported transactions.

## Engine modules (`backend/app/engine/`)

| Module | Responsibility |
| --- | --- |
| `eligibility.py` | Five-tier eligibility (listed → research data → broker → account → owner restrictions); `BrokerProfile` interface; manual profile from settings; imported broker instrument lists (Trading 212 / InvestEngine / Freetrade exports when the owner supplies them). |
| `scoring.py` | Financial-strength, growth and valuation checklists that respect business type (no P/E for loss-makers, no equity valuation for ETFs or crypto). |
| `candidates.py` | Turns screening results + snapshots + FX + eligibility into ranked `Candidate`s, recording a rejection reason for every excluded security. |
| `allocator.py` | Pure deterministic constrained allocation. No I/O. |
| `constraints.py` | Independent post-hoc validator. |
| `plans.py` | Loads state, runs allocator + sensitivity scenarios, builds the BUY/ACCUMULATE/HOLD/REDUCE/EXIT/WATCH/WAIT items, diffs against the previous plan, persists plan, items and journal entries. |
| `radar.py` | Compares screening history, detects new opportunities / improvements / deteriorations / valuation moves / stale holdings, tests portfolio suitability with the allocator, writes deduplicated alerts and research candidates. |
| `journal.py` | Horizon evaluation (1m/3m/6m/1y) against benchmarks with price-only, point-in-time lookups. |
| `backtest.py` | Walk-forward evaluation of screening rules on stored history with no look-ahead. |

## Allocation method (v1, deterministic)

1. `T = holdings value + ledger cash + new contribution` (contribution not double-counted if already deposited).
2. Cash reserve = `max(target cash %, minimum cash %) × T`; investable = available − reserve.
3. Category gap = `max(0, target weight × T − current value)`. Investable money is distributed in proportion to gaps (rebalancing through new money); any excess follows target weights.
4. Within a category, candidates are ranked by `composite = opportunity × (1 − risk/200) × data quality/100`; current holdings whose thesis is intact receive a configurable switching hysteresis so a marginally higher score never displaces them.
5. Score-weighted water-filling across the top *n* candidates, clipped by position, sector, speculative-tier, crypto and minimum-order limits, net of broker fees and FX costs, whole shares when fractional trading is unavailable.
6. Unplaced money is retained as cash with an explicit WAIT reason.
7. Sales (REDUCE/EXIT) are proposed only for deteriorating theses or limit breaches, bounded by the monthly turnover cap, and listed separately; proceeds are never silently reinvested.
8. Sensitivity: the allocation is re-run with equal scores and with a doubled risk penalty; each recommendation reports how many scenarios selected it.

No expected-return estimates are used, so weights cannot be destabilised by return forecasts. Mean-variance or other optimisers will only be added if a walk-forward evaluation shows a measurable benefit.

## Data collections (MongoDB)

Existing collections are kept. Added: `monthly_investment_plans`, `recommendation_decisions`, `alerts`, `research_candidates`, `screening_history`, `broker_instruments`, `preference_history`, `strategy_evaluations`. Plans, recommendations and journal entries are append-only; a new plan never overwrites an older one.

## Deployment target (not executed)

Vercel (Next.js) → Render web service (FastAPI) + Render background worker (Dramatiq) + one scheduler worker → MongoDB Atlas (M0/M10 replica set) + managed Redis (Upstash/Render Key Value) → object storage for Parquet. See `docs/DEPLOYMENT.md`. No DNS, hosting or production change is made without explicit approval.
