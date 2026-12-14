"use client";
import { useState } from "react";
import { useApi } from "@/hooks/use-api";
import { ErrorState } from "@/components/ui";
import type { SecuritySearch } from "@/types/api";

export function AssetPicker({ required = false, name = "asset_id" }: { required?: boolean; name?: string }) {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const { data, error, loading, reload } = useApi<SecuritySearch>(`securities?q=${encodeURIComponent(query)}&page=1&page_size=100`);
  return <div className="asset-picker"><label>Find a security<div className="picker-search"><input value={search} maxLength={100} onChange={(event) => setSearch(event.target.value)} placeholder="Company or ticker"/><button type="button" className="button secondary" onClick={() => setQuery(search.trim())}>Find</button></div></label><label>Security<select name={name} required={required} defaultValue=""><option value="">{loading ? "Loading securities…" : "Select a supported security"}</option>{data?.items.map((asset) => <option key={asset.id} value={asset.id}>{asset.name} · {asset.ticker} · {asset.exchange}</option>)}</select></label>{error && <ErrorState message={error} retry={reload}/>}</div>;
}
