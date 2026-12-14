"use client";
import { useState, type FormEvent } from "react";
import { Plus, Wallet } from "lucide-react";
import { AssetPicker } from "@/components/asset-picker";
import { Evidence } from "@/components/evidence";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Loading, PageHeading, Panel, SectionTitle } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { api } from "@/lib/api";
import { dateLabel, money } from "@/lib/format";
import type { Portfolio, PortfolioSummary, Transaction } from "@/types/api";

function Ledger({ portfolio }: { portfolio: Portfolio }) {
  const summary = useApi<PortfolioSummary>(`portfolios/${portfolio.id}/summary`);
  const transactions = useApi<Transaction[]>(`portfolios/${portfolio.id}/transactions`);
  const [kind, setKind] = useState("deposit");
  const [currency, setCurrency] = useState("GBP");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [idempotency, setIdempotency] = useState(() => crypto.randomUUID());
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setPending(true); setError(null); setMessage(null);
    const fields = new FormData(event.currentTarget);
    const body: Record<string, unknown> = { kind, currency, occurred_at: new Date(String(fields.get("occurred_at"))).toISOString(), idempotency_key: idempotency };
    for (const key of ["asset_id", "quantity", "price", "amount", "fx_to_gbp", "fee_gbp", "notes"]) { const value = fields.get(key); if (typeof value === "string" && value.trim()) body[key] = value.trim(); }
    try { await api(`portfolios/${portfolio.id}/transactions`, { method: "POST", body: JSON.stringify(body) }); setIdempotency(crypto.randomUUID()); setMessage("Transaction recorded. Holdings are calculated from your ledger."); summary.reload(); transactions.reload(); }
    catch (error) { setError(error instanceof Error ? error.message : "Transaction could not be recorded."); }
    finally { setPending(false); }
  }
  const needsAsset = ["buy", "sell", "split", "dividend"].includes(kind);
  const trade = kind === "buy" || kind === "sell";
  return <>{summary.loading && <Loading/>}{summary.error && <ErrorState message={summary.error} retry={summary.reload}/>} {summary.data && <><div className="portfolio-stats">{[["Total value (GBP)", summary.data.total_value_gbp], ["Cash", summary.data.cash_gbp], ["Net invested capital", summary.data.total_invested_gbp], ["Realised profit / loss", summary.data.realised_pnl_gbp], ["Unrealised profit / loss", summary.data.unrealised_pnl_gbp], ["Cost basis", summary.data.cost_basis_gbp]].map(([label, value]) => <Panel key={label}><span>{label}</span><strong>{money(value)}</strong></Panel>)}</div><Panel><SectionTitle title="Your holdings" subtitle="DERIVED FROM RECORDED TRANSACTIONS"/>{summary.data.holdings.length ? <div className="table-scroll"><table><thead><tr><th>Asset</th><th>Quantity</th><th>Cost basis (GBP)</th><th>Market value (GBP)</th><th>Unrealised P/L (GBP)</th></tr></thead><tbody>{summary.data.holdings.map((holding) => <tr key={holding.asset_id}><td>{holding.ticker}</td><td>{holding.quantity}</td><td>{money(holding.cost_basis_gbp)}</td><td>{money(holding.market_value_gbp)}</td><td>{money(holding.unrealised_pnl_gbp)}</td></tr>)}</tbody></table></div> : <EmptyState title="Your ledger is ready" detail="Record a deposit and purchase to begin. Missing market quotes will stay unavailable."/>}<Evidence value={summary.data.limitations}/></Panel></>}
    <Panel className="ledger-form"><SectionTitle title="Record a transaction" subtitle="LEDGER ENTRY · NO TRADE EXECUTION"><Wallet size={21}/></SectionTitle><p className="section-description">Record an event that has already occurred. This form does not contact a broker or place an order. Amounts and exchange rates are submitted as exact decimal strings.</p><form onSubmit={submit}><div className="form-grid"><label>Transaction type<select value={kind} onChange={(event) => { setKind(event.target.value); setIdempotency(crypto.randomUUID()); }}>{["deposit", "buy", "sell", "dividend", "withdrawal", "fee", "split"].map((value) => <option key={value} value={value}>{value}</option>)}</select></label><label>Occurred at (your local time)<input name="occurred_at" type="datetime-local" required/></label>{needsAsset && <AssetPicker required/>}<label>Transaction currency<select value={currency} onChange={(event) => setCurrency(event.target.value)}>{["GBP", "USD", "GBX", "EUR", "INR"].map((value) => <option key={value}>{value}</option>)}</select></label>{(trade || kind === "split") && <label>{kind === "split" ? "Split factor (2 for a 2-for-1 split)" : "Quantity"}<input name="quantity" inputMode="decimal" type="number" min="0.00000001" step="any" required/></label>}{trade && <label>Unit price (transaction currency)<input name="price" type="number" min="0" step="any" required/></label>}{!trade && kind !== "split" && <label>Amount (transaction currency)<input name="amount" type="number" min="0.01" step="any" required/></label>}{!["GBP", "GBX"].includes(currency) && <label>Historical FX: GBP per 1 {currency}<input name="fx_to_gbp" type="number" min="0.00000001" step="any" required/><small>Use the observed rate on the transaction date, not today’s rate.</small></label>}{trade && <label>Additional fee (GBP)<input name="fee_gbp" type="number" min="0" step="0.01" defaultValue="0"/></label>}<label>Notes<input name="notes" maxLength={1000} placeholder="Optional context"/></label></div>{error && <ErrorState message={error}/>}<div className="form-actions"><span className="saved-message" role="status">{message}</span><Button type="submit" disabled={pending}>{pending ? "Recording…" : "Record transaction"}</Button></div></form></Panel><Panel><SectionTitle title="Transaction history" subtitle="AUTHORITATIVE LEDGER"/>{transactions.loading && <Loading/>}{transactions.error && <ErrorState message={transactions.error} retry={transactions.reload}/>} {transactions.data?.length ? <div className="table-scroll"><table><thead><tr><th>Date</th><th>Event</th><th>Asset</th><th>Quantity</th><th>Unit price</th><th>Amount</th></tr></thead><tbody>{transactions.data.map((transaction) => <tr key={transaction.id}><td>{dateLabel(transaction.occurred_at, true)}</td><td>{transaction.kind}</td><td>{transaction.asset_id ?? "—"}</td><td>{transaction.quantity ?? "—"}</td><td>{transaction.price ? money(transaction.price, transaction.currency) : "—"}</td><td>{transaction.amount ? money(transaction.amount, transaction.currency) : "—"}</td></tr>)}</tbody></table></div> : transactions.data && <EmptyState title="No transactions recorded" detail="Your first recorded event will appear here."/>}</Panel></>;
}

export default function PortfolioPage() {
  const { data, error, loading, reload } = useApi<Portfolio[]>("portfolios");
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  async function create(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setCreating(true); setCreateError(null); const fields = new FormData(event.currentTarget); try { const portfolio = await api<Portfolio>("portfolios", { method: "POST", body: JSON.stringify({ name: fields.get("name") }) }); setSelected(portfolio.id); reload(); } catch (error) { setCreateError(error instanceof Error ? error.message : "Could not create portfolio."); } finally { setCreating(false); } }
  const portfolio = data?.find((item) => item.id === selected) ?? data?.[0];
  return <><PageHeading eyebrow="A LEDGER, NOT A GUESS" title="Portfolio manager" description="Record transactions and inspect holdings, cost basis, cash and observed valuations."/>{loading && <Loading/>}{error && <ErrorState message={error} retry={reload}/>}<Panel><div className="portfolio-switcher">{data && data.length > 0 && <label>Active portfolio<select value={portfolio?.id ?? ""} onChange={(event) => setSelected(event.target.value)}>{data.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}<form onSubmit={create}><label htmlFor="portfolio-name">New portfolio name</label><div className="inline-actions"><input id="portfolio-name" name="name" required maxLength={100} placeholder="Personal investments"/><Button disabled={creating}><Plus size={16}/>{creating ? "Creating…" : "Create portfolio"}</Button></div></form></div>{createError && <ErrorState message={createError}/>}</Panel>{portfolio && <div className="results-stack"><Ledger key={portfolio.id} portfolio={portfolio}/></div>}</>;
}
