export function money(
  value: number | string | null,
  currency = "GBP",
  compact = false,
): string {
  if (value === null || !Number.isFinite(Number(value))) return "Unavailable";
  const numeric = Number(value);
  if (currency === "GBX" || currency === "GBp") {
    return `${new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 }).format(numeric)} GBX`;
  }
  try {
    return new Intl.NumberFormat("en-GB", {
      style: "currency",
      currency,
      currencyDisplay: "symbol",
      minimumFractionDigits: compact ? 0 : 2,
      maximumFractionDigits: compact ? 0 : 2,
      ...(compact && Math.abs(numeric) >= 1e6
        ? { notation: "compact" as const }
        : {}),
    }).format(numeric);
  } catch {
    return `${numeric.toLocaleString("en-GB")} ${currency}`;
  }
}

export function dateLabel(value: string | null, withTime = false): string {
  if (!value) return "Unavailable";
  const date = new Date(value.length === 10 ? `${value}T12:00:00Z` : value);
  if (Number.isNaN(date.getTime())) return "Unavailable";
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Europe/London",
    ...(withTime
      ? {
          hour: "2-digit" as const,
          minute: "2-digit" as const,
          timeZoneName: "short" as const,
        }
      : {}),
  }).format(date);
}

export function numberLabel(value: number | null): string {
  return value === null
    ? "Unavailable"
    : new Intl.NumberFormat("en-GB", {
        notation: "compact",
        maximumFractionDigits: 2,
      }).format(value);
}
