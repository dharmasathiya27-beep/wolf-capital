"use client";

import { useState } from "react";
import { ArrowUpRight, Check, Search, Star } from "lucide-react";
import { PriceChart } from "@/components/price-chart";
import {
  EmptyState,
  ErrorState,
  FixtureNotice,
  Loading,
  PageHeading,
  Panel,
  SectionTitle,
  Tag,
} from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel, money, numberLabel } from "@/lib/format";
import type { Asset, Snapshot, SecuritySearch, UniverseCoverage } from "@/types/api";

function AssetDetail({ asset }: { asset: Asset }) {
  const [period, setPeriod] = useState("1mo");
  const { data, error, loading, reload } = useApi<Snapshot>(
    `assets/${encodeURIComponent(asset.id)}/snapshot?period=${period}`,
  );
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved">(
    "idle",
  );
  const [saveError, setSaveError] = useState<string | null>(null);
  async function save() {
    setSaveState("saving");
    setSaveError(null);
    try {
      await api("watchlist", {
        method: "POST",
        body: JSON.stringify({ asset_id: asset.id }),
      });
      setSaveState("saved");
    } catch (error) {
      setSaveError(
        error instanceof Error
          ? error.message
          : "Could not save this investment.",
      );
      setSaveState("idle");
    }
  }
  const sourceUrl =
    data?.quote.source_url && /^https?:\/\//.test(data.quote.source_url)
      ? data.quote.source_url
      : null;
  return (
    <Panel className="asset-detail">
      <div className="asset-title">
        <div>
          <div className="asset-meta">
            <Tag color="green">{asset.ticker}</Tag>
            <span>
              {asset.exchange ?? "Exchange unavailable"} · {asset.currency}
            </span>
          </div>
          <h2>{asset.name}</h2>
          <p>
            {asset.asset_type === "etf"
              ? "Exchange-traded fund"
              : asset.asset_type === "crypto"
                ? "Cryptocurrency"
                : "Equity"}
            {asset.country ? ` · ${asset.country}` : ""}
          </p>
        </div>
        <button
          className={`button ${saveState === "saved" ? "subtle" : "secondary"}`}
          onClick={save}
          disabled={saveState !== "idle"}
        >
          {saveState === "saved" ? <Check size={16} /> : <Star size={16} />}{" "}
          {saveState === "saving"
            ? "Saving…"
            : saveState === "saved"
              ? "Saved to watchlist"
              : "Add to watchlist"}
        </button>
      </div>
      {saveError && (
        <div className="inline-error" role="alert">
          {saveError}
        </div>
      )}
      <div className="chart-periods" role="group" aria-label="Chart period">
        {[
          ["1mo", "1M"],
          ["3mo", "3M"],
          ["6mo", "6M"],
          ["1y", "1Y"],
        ].map(([value, label]) => (
          <button
            key={value}
            className={period === value ? "selected" : ""}
            aria-pressed={period === value}
            onClick={() => setPeriod(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {loading && (
        <Loading text="Retrieving prices from the configured provider…" />
      )}
      {error && <ErrorState message={error} retry={reload} />}
      {data && (
        <>
          {data.mode === "fixture" && <FixtureNotice />}
          {data.stale && (
            <div className="notice warning">
              <p>
                The latest available market observation is stale. Review the
                source timestamp before using this observation.
              </p>
            </div>
          )}
          <div className="quote-price">
            {money(data.quote.price, data.quote.currency)}
            <span>{data.quote.currency} · latest available price</span>
          </div>
          {data.history.length ? (
            <>
              <PriceChart snapshot={data} />
              <details className="history-table">
                <summary>
                  View accessible price data · {data.history.length}{" "}
                  observations
                </summary>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th>Close ({data.quote.currency})</th>
                        <th>Volume</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.history.map((point) => (
                        <tr key={point.date}>
                          <td>{dateLabel(point.date)}</td>
                          <td>{money(point.close, data.quote.currency)}</td>
                          <td>{numberLabel(point.volume)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            </>
          ) : (
            <EmptyState
              title="No price history available"
              detail="The configured provider has not supplied history for this investment."
            />
          )}
          <div className="metrics-grid">
            <div>
              <span>Market capitalisation</span>
              <strong>
                {data.quote.market_cap === null
                  ? "Unavailable"
                  : data.quote.market_cap_currency
                    ? money(
                        data.quote.market_cap,
                        data.quote.market_cap_currency,
                        true,
                      )
                    : numberLabel(Number(data.quote.market_cap))}
              </strong>
              <small>
                {data.quote.market_cap_currency ?? "Currency not supplied"}
              </small>
            </div>
            <div>
              <span>Price / earnings</span>
              <strong>
                {data.quote.pe_ratio === null
                  ? "Unavailable"
                  : `${data.quote.pe_ratio.toFixed(2)}×`}
              </strong>
              <small>Trailing ratio, where available</small>
            </div>
            <div>
              <span>Dividend yield</span>
              <strong>
                {data.quote.dividend_yield === null
                  ? "Unavailable"
                  : `${(data.quote.dividend_yield * 100).toFixed(2)}%`}
              </strong>
              <small>Provider-reported trailing yield</small>
            </div>
            <div>
              <span>Trading volume</span>
              <strong>{numberLabel(data.quote.volume)}</strong>
              <small>{data.quote.volume_unit}</small>
            </div>
          </div>
          <div className="data-provenance">
            <div>
              <span>Source</span>
              <strong>
                {data.quote.source}
                {sourceUrl && (
                  <a
                    href={sourceUrl}
                    target="_blank"
                    rel="noreferrer"
                    aria-label={`Open ${data.quote.source} source`}
                  >
                    <ArrowUpRight size={14} />
                  </a>
                )}
              </strong>
            </div>
            <div>
              <span>Market observation</span>
              <strong>{dateLabel(data.quote.as_of, true)}</strong>
            </div>
            <div>
              <span>Retrieved</span>
              <strong>{dateLabel(data.quote.retrieved_at, true)}</strong>
            </div>
          </div>
          {!!data.indicators && <details className="assumptions"><summary>Calculated technical indicators</summary><div className="metrics-grid">{Object.entries(data.indicators).map(([key, value]) => <div key={key}><span>{key.replaceAll("_", " ")}</span><strong>{value === null ? "Unavailable" : typeof value === "number" ? value.toFixed(2) : value}</strong></div>)}</div><p>Historical indicators support research; they do not predict prices.</p></details>}
          <p className="fine-print">History basis: {data.history_basis}</p>
          {data.warnings.length > 0 && (
            <div className="provider-warnings">
              <strong>Data notes</strong>
              <ul>
                {data.warnings.map((warning, index) => (
                  <li key={index}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
          <p className="fine-print">
            Historical prices describe past observations. They do not predict
            future returns. Missing metrics are shown as unavailable.
          </p>
        </>
      )}
    </Panel>
  );
}

export default function MarketsPage() {
  const [query, setQuery] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [selected, setSelected] = useState<Asset | null>(null);
  const [filters, setFilters] = useState<Record<string, string>>({ market_cap_currency: "USD" });
  const [page, setPage] = useState(1);
  const universe = useApi<UniverseCoverage>("universe/coverage");
  const params = new URLSearchParams({ q: searchQuery, page: String(page), page_size: "20", ...filters });
  const { data, error, loading, reload } = useApi<SecuritySearch>(`securities?${params}`);
  function filter(key: string, value: string) { setFilters((previous) => ({ ...previous, [key]: value })); setPage(1); }

  return (
    <>
      <PageHeading
        eyebrow="FOLLOW YOUR CURIOSITY"
        title="Market explorer"
        description="Find an investment. Examine the evidence. Build your perspective."
      />
      <Panel className="search-panel">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setSearchQuery(query.trim()); setPage(1);
          }}
        >
          <Search size={20} />
          <label className="sr-only" htmlFor="asset-search">
            Search supported investments by name or ticker
          </label>
          <input
            id="asset-search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search a company, ticker, fund or cryptocurrency…"
            maxLength={100}
          />
          <button className="button primary" type="submit">
            Search <ArrowUpRight size={16} />
          </button>
        </form>
        <p>
          Search the supported universe, including Microsoft, Nvidia, Alphabet,
          Bitcoin and Ethereum. Coverage is limited and configurable.
        </p>
      </Panel>
      <Panel className="universe-filters"><div className="filter-grid">
        {[["exchange", "Exchange", universe.data?.exchanges], ["country", "Country", universe.data?.countries], ["sector", "Sector", universe.data?.sectors]].map(([key, label, options]) => <label key={String(key)}>{String(label)}<select value={filters[String(key)] ?? ""} onChange={(event) => filter(String(key), event.target.value)}><option value="">All {String(label).toLowerCase()}s</option>{Array.isArray(options) && options.map((option) => <option key={option} value={option}>{option}</option>)}</select></label>)}
        <label>Investment type<select value={filters.asset_type ?? ""} onChange={(event) => filter("asset_type", event.target.value)}><option value="">All types</option><option value="stock">Equities</option><option value="etf">ETFs</option><option value="crypto">Cryptocurrency</option></select></label>
        <label>Market cap currency<select value={filters.market_cap_currency} onChange={(event) => filter("market_cap_currency", event.target.value)}>{["USD", "GBP", "EUR", "INR"].map((currency) => <option key={currency}>{currency}</option>)}</select></label>
        <label>Minimum market cap ({filters.market_cap_currency})<input type="number" min="0" value={filters.min_market_cap ?? ""} onChange={(event) => filter("min_market_cap", event.target.value)} placeholder="No minimum"/></label>
      </div><p className="fine-print">{data ? `${data.coverage.total_assets} catalogued securities · ${data.coverage.priced_assets} with stored prices. ` : "Coverage is loading. "}Coverage is limited to configured sources. Listing availability does not establish access through your broker. A market-cap minimum only matches observations in the selected currency; no FX conversion is assumed.</p>{universe.error && <ErrorState message={universe.error} retry={universe.reload}/>}</Panel>
      <div className="market-layout">
        <Panel className="asset-list">
          <SectionTitle
            title="Supported investments"
            subtitle={
              data ? `${data.total} RESULTS · PAGE ${data.page}` : "YOUR RESEARCH UNIVERSE"
            }
          />
          {loading && <Loading text="Searching investments…" />}
          {error && <ErrorState message={error} retry={reload} />}
          <div className="asset-results">
            {data?.items.map((asset) => (
              <button
                key={asset.id}
                className={`asset-result ${selected?.id === asset.id ? "selected" : ""}`}
                onClick={() => setSelected(asset)}
                aria-pressed={selected?.id === asset.id}
              >
                <span className={`ticker-avatar ${asset.asset_type}`}>
                  {asset.ticker.slice(0, 2)}
                </span>
                <span>
                  <strong>
                    {asset.ticker}
                    <small>{asset.currency}</small>
                  </strong>
                  <span>{asset.name}</span>
                </span>
                <ArrowUpRight size={15} />
              </button>
            ))}
          </div>
          {data?.items.length === 0 && (
            <EmptyState
              title="No matching investments"
              detail="Try another company name or ticker in the configured universe."
            />
          )}
          {data && <div className="pagination"><button className="button secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button><span>Page {page} of {Math.max(1, Math.ceil(data.total / data.page_size))}</span><button className="button secondary" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>Next</button></div>}
        </Panel>
        {selected ? (
          <AssetDetail key={selected.id} asset={selected} />
        ) : (
          <Panel>
            <EmptyState
              title="Bring an investment into focus"
              detail="Select a supported security to view price history, available metrics and source details."
            />
          </Panel>
        )}
      </div>
    </>
  );
}
