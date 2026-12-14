# Phase 1 calculation conventions

All planning values are in GBP. Goal opening balances are hypothetical, user-supplied scenario inputs. Phase 1 does not derive them from actual holdings, transactions or live quote conversion.

## Contributions and allocations

The default monthly budget is £400. Category weights initially are 50% Wealth Builder, 20% Growth Engine, 20% Multibagger Hunter, 5% Cryptocurrency and 5% Cash reserve. Weights must be non-negative and sum to 100%; invalid updates are rejected.

Each goal independently uses the entire configured monthly budget. The two default goals are alternative progress checks, not separate pots of money whose projected values can be added together.

A category's illustrative contribution is `monthly_budget × category_weight / 100`. This is a budget split, not a buy recommendation or an order. No securities are purchased.

## Goal timing

The projection counts future calendar month ends strictly after the calculation date and on or before the target date. A contribution occurs at each included month end. A month-end calculation does not assume another contribution for the same day. The default targets, 31 December 2028 and 31 December 2031, include their target month ends.

Let:

- `P` be the user-entered opening balance.
- `C` be the assumed monthly contribution.
- `n` be the number of remaining contribution dates.
- `a` be the assumed effective annual return as a decimal.
- `r = (1 + a)^(1/12) − 1` be the effective monthly return.

The future value with contributions at month end is:

```text
A(r, n) = ((1 + r)^n − 1) / r
future_value = P × (1 + r)^n + C × A(r, n)
```

For zero assumed return, `A(0, n) = n` and `future_value = P + C × n`. With no remaining contribution dates, the opening balance remains the projected balance.

Required monthly contribution under the same assumption is:

```text
required_monthly = max(0, (target − P × (1 + r)^n) / A(r, n))
```

When no contribution dates remain, a future monthly payment cannot close a shortfall; the API identifies that case rather than dividing by zero. The unfilled target is `max(0, target − projected_value)`. Current progress uses the opening balance relative to the target, not the projected value relative to the target.

An effective annual assumption of 5% is an editable input. It is compounded through the monthly conversion above, rather than treating 5% / 12 as an equivalent effective rate. Negative assumed returns are supported within the validated domain. Calculations are unit tested for zero returns, negative returns, date boundaries and expired horizons.

Validated target dates run from 1 January 2000 through 31 December 2100, and annual-return inputs run from −95% through +100%. Decimal calculations use a precision of 64 digits before monetary results are rounded to pennies. These technical bounds keep scenario calculations finite; they do not imply that any particular return assumption is realistic.

## Interpretation and exclusions

The contribution amounts are planned payments, not guaranteed future contributions. The opening balance does not represent verified invested capital. The projected gain is calculated from assumptions and is not historical profit.

Phase 1 assumes a constant monthly payment, constant effective return and continuous availability of those payments. It excludes tax, trading fees, inflation, changing contributions, volatility, sequence-of-returns risk and cash-flow timing within a month. These are explicitly future modeling work. A deterministic shortfall is not a probability of failure. Monte Carlo probabilities and required annualized-return solving are not claimed in this release.

## Quote currency

Provider prices retain their quote currency. `GBX` denotes pence sterling: `100 GBX = 1 GBP`. Any display normalization must scale every relevant price consistently and retain the original quote context. USD quotes are not displayed as pounds without an FX rate. Market metrics unavailable from a provider are represented as missing; `0` is reserved for an actual reported zero.

## Level 3 engines (December 2026)

All money is `Decimal`, rounded **down** to the penny for spending so purchases plus costs can never exceed available cash; estimated costs are rounded **up**. Scores are heuristic checklists, never probabilities.

### Screening strategies v2 (`backend/app/screeners`)
- Each rule `(metric, min, max, weight)` is *required*, *optional* or a *gate*. Missing required metric → `insufficient_data`. Failed gate (e.g. small-cap market-cap band, moonshot cash runway) → `ineligible`.
- Opportunity = passed weight ÷ observable weight × 100, only when ≥ 60 % of weight is observable; eligible at ≥ 70.
- Data quality = observable weight (0 if evidence is stale, synthetic, future-dated or lacks provenance).
- Risk = share of observable risk checks flagged; thresholds are calibrated per asset class (crypto: volatility > 100 %, drawdown < −70 %; ETFs: > 30 %, < −35 %; equities: > 50 %, < −40 %).
- Market cap and average daily turnover (mean close × volume of the last 20 bars) are converted to GBP with the ECB rate for the quote currency; GBX is divided by 100.
- Financial-strength, growth and valuation are separate checklists; P/E is ignored for loss-makers and equity valuation is not applied to funds or crypto.
- SEC-derived: gross margin, share dilution (diluted shares YoY), long-term-debt growth, cash runway = cash ÷ (−FCF/12), capped at 600 months when FCF ≥ 0.

### Candidate gates (`engine/candidates.py`)
Live mode only; current strategy version; screen ≤ 8 days old; opportunity ≥ minimum; ≥ 2 observable risk checks and risk ≤ maximum; data quality ≥ minimum; price ≤ 96 h old (crypto ≤ 48 h); ECB FX within 7 days; turnover ≥ minimum liquidity (crypto without volume: market cap ≥ £10bn proxy, labelled); broker eligibility not `ineligible`. Composite = opportunity × (1 − risk/200) × data quality/100; ties broken by the mean of the secondary scores, then asset ID.

### Allocation (`engine/allocator.py`) and validation (`engine/constraints.py`)
See `TARGET_ARCHITECTURE.md` for the eight steps. Minimum position = max(minimum position, broker minimum, fixed fee × 100 ÷ maximum fee %, one share if not fractional). Diversified funds use the fund position limit and are exempt from sector limits; the speculative limit applies to the moonshot tier; crypto has its own limit. The validator recomputes every limit independently; 300 randomised scenarios are tested.

### Sensitivity
Each plan is re-run with equal scores and with a doubled risk penalty; each recommendation reports in how many of the three scenarios it was selected.

### Thesis status (`engine/thesis.py`)
Broken: delisted/suspended, runway < 6 months, interest cover < 1 with negative FCF, or drawdown < −70 %. Deteriorating: ≥ 2 of declining revenue, negative FCF, dilution > 15 %, debt/equity > 2, drawdown < −40 %, or risk score ≥ 60. Broken → EXIT, deteriorating → REDUCE half, both bounded by the monthly turnover limit and never reinvested in the same plan.

### Journal and backtests
Journal horizons (1m/3m/6m/1y) use the first stored close on/after the horizon date, only after that date has passed; benchmark VWRL (BTC for crypto); price-only. Backtests truncate history to each rebalance date before screening, equal-weight selections, charge 30 bps per round trip on turnover, assume a zero risk-free rate and disclose survivorship bias and cash (warm-up) periods.

### Goal intelligence
Scenario returns are fixed: conservative 2 %, base = goal assumption, optimistic 8 %. Required monthly contribution solves the month-end annuity for the target; contribution-growth scenario raises contributions 10 % a year; the inflation-adjusted target uses 2.5 %. Progress uses the ledger value and splits contributions from gains.
