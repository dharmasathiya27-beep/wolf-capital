# Market data policy and implemented providers

Live mode is the default. Phase 1 ships a configurable internal asset catalog, not a global exchange directory. Search matches that catalog locally. Market snapshots are requested only for supported assets.

## Provider coverage

| Provider | Implemented use | Limitations |
| --- | --- | --- |
| Yahoo Finance through `yfinance` | Historical stock/ETF observations and available quote/company metrics; BTC-GBP/ETH-GBP as a crypto fallback. | Prototype source, potentially delayed or missing data, external schema/access changes, not an exchange feed or complete fundamentals service. |
| CoinGecko | Bitcoin and Ethereum [markets](https://docs.coingecko.com/reference/coins-markets) and [daily price samples](https://docs.coingecko.com/reference/coins-id-market-chart) in GBP. Optional Demo key sent in `x-cg-demo-api-key`. | Availability, historical range and quotas depend on the provider and account. Daily price samples do not supply real daily open/high/low or traded units. |
| Synthetic development fixture | Reproducible examples for supported catalog assets in explicit fixture mode. | Fixed synthetic observations anchored at 1 January 2025. Never a live quote or historical fact. |

Accepted snapshot periods are `1mo`, `3mo`, `6mo` and `1y`. Longer ranges and other provider integrations are future work. A missing provider field remains `null`, including unavailable crypto OHLCV fields. Negative P/E ratios are retained where reported rather than being rewritten as a favorable valuation. Dividend yield uses the provider's fractional yield convention.

Yahoo history uses unadjusted `Close` with `auto_adjust=False`. It is a price series, not total-return performance including dividends. Corporate actions and their accounting effects are not applied to an actual portfolio in Phase 1. CoinGecko points are daily sampled prices; do not infer candlesticks or traded-volume units from them.

## Freshness and provenance

Responses carry provider name, source URL, observation time (`as_of`), retrieval time and warnings. Observation time identifies the market data; retrieval time identifies when Wolf Capital fetched it. Refreshing an old observation does not make its market timestamp current.

The service warns when cryptocurrency observations are more than one hour old and security observations more than four days old. Those coarse thresholds account for different market schedules but do not guarantee that a quote is suitable for execution. Interpret source timestamps and the relevant trading calendar directly.

GBP, USD and GBX are preserved as quote currencies. Yahoo's `GBp` label is normalized to `GBX` without multiplying or dividing chart prices. For a pence-quoted security, market capitalization can still be in GBP; price currency and market-cap currency must not be conflated.

## Requests, retries and caching

The service uses a 120-second in-memory snapshot TTL, a 256-entry bound and deduplication of concurrent identical requests. Provider request starts are spaced at least one second for Yahoo and three seconds for CoinGecko within a process. A Yahoo operation can cause several underlying `yfinance` requests; these limits are not a global provider-quota guarantee.

The API additionally stores snapshots in PostgreSQL, keyed by asset, period and live/fixture mode, with a default 900-second reuse window (`CACHE_TTL_SECONDS`). Historical rows are upserted by asset, date, source and mode to avoid duplicate observations. Cached requests remain available while an unrelated provider request is in progress. Provider-level deduplication and rate controls bound work within a process; multi-process deployments need shared quota coordination.

Transient requests receive up to three attempts with exponential 0.5/1-second backoff. `Retry-After` is honored with a ten-second cap. HTTPX requests use a five-second connection timeout and ten-second read timeout, with at most four connections. Yahoo has a ten-second history request timeout, a 45-second operation bound and a two-thread worker bound. Synchronous third-party work may continue until its own timeout after a caller times out.

The full provider snapshot has a 50-second deadline covering rate-limit waits, retries and crypto fallback. Quotes more than five minutes beyond retrieval time and daily history more than one UTC day beyond retrieval are rejected. Available OHLC ranges are validated. Crypto volume from Yahoo is omitted where its units cannot be verified.

These controls reduce load but do not promise access. Public provider limits may be stricter, can vary by account or IP, and can change. Check [CoinGecko's current plan limits](https://www.coingecko.com/en/api/pricing) before running multiple processes or scheduled requests. CoinGecko counts unsuccessful requests toward minute limits according to its [usage policy](https://support.coingecko.com/articles/1864417806-how-does-Coingecko-api-count-the-api-usage-credit).

Phase 1 does not implement incremental historical provider requests or scheduled refreshes. It fetches a requested supported period. Future persistent analytical datasets should request only missing intervals and record corporate-action changes explicitly.

## Failures and explicit fixtures

For crypto, a CoinGecko failure can trigger a labelled Yahoo live-provider fallback. Fallback data remains live-source data with its own attribution and limitations. If providers fail after an earlier successful request, the API can return its previously persisted observation with an explicit stale flag and provider-unavailable warning. Without such stored data, it returns an error. It never substitutes the synthetic fixture provider automatically.

Select development fixtures explicitly:

```dotenv
MARKET_DATA_MODE=fixture
```

Restart the backend after changing modes. Fixture responses are labelled `Synthetic development fixture` and carry warnings. Do not interpret their changing price paths, metrics or company examples as current investment evidence. Unit tests use mocked responses and these deterministic examples, with no external API calls.

## Licensing, attribution and future integrations

Use provider data within its applicable terms and entitlements. `yfinance` identifies itself as an independent research/educational tool and asks users to consult Yahoo's data terms; see the [project's official notice](https://github.com/ranaroussi/yfinance). Do not bypass access restrictions or redistribute data on the assumption that public retrieval grants a redistribution license.

CoinGecko requires source attribution for its Demo plan. Display its provider/source link alongside observations and retain attribution in exported reports. See [CoinGecko's API terms and attribution information](https://www.coingecko.com/en/api).

SEC EDGAR, FRED, Alpha Vantage, Financial Modeling Prep, official filings and news feeds are not active integrations in Phase 1. Additions must define authentication, request quotas, supported fields, attribution, availability timestamps and license constraints before entering research or backtesting pipelines.
