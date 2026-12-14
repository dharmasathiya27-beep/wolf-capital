import { dateLabel } from "@/lib/format";

/** Render provider and AI text as inert React text, never executable HTML. */
export function Evidence({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (value === null || value === undefined) return <span className="muted">Unavailable</span>;
  if (typeof value === "boolean") return <span>{value ? "Yes" : "No"}</span>;
  if (typeof value === "string") {
    if (/^https?:\/\/[^\s]+$/.test(value)) return <a className="source-link" href={value} target="_blank" rel="noreferrer">{value}</a>;
    return <span className="evidence-text">{value}</span>;
  }
  if (typeof value === "number") return <span>{value.toLocaleString("en-GB")}</span>;
  if (depth > 6) return <span>Additional nested data omitted.</span>;
  if (Array.isArray(value)) return value.length ? <ul className="evidence-list">{value.map((item, index) => <li key={index}><Evidence value={item} depth={depth + 1}/></li>)}</ul> : <span className="muted">No evidence supplied</span>;
  if (typeof value === "object") return <dl className="evidence-fields">{Object.entries(value).map(([key, item]) => <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd><Evidence value={item} depth={depth + 1}/></dd></div>)}</dl>;
  return null;
}

export function Timestamp({ value }: { value: string | null }) { return <span className="tiny-label">{value ? dateLabel(value, true) : "No successful run yet"}</span>; }
