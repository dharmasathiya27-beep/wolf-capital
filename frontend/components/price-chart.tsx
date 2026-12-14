"use client";

import { useEffect, useRef, useState } from "react";
import { AreaSeries, ColorType, createChart } from "lightweight-charts";
import { money } from "@/lib/format";
import type { Snapshot } from "@/types/api";

export function PriceChart({ snapshot }: { snapshot: Snapshot }) {
  const container = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => {
    if (!container.current) return;
    const chart = createChart(container.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#111917" }, textColor: "#a3b8aa", fontFamily: "Arial, sans-serif", fontSize: 12, attributionLogo: true },
      grid: { vertLines: { color: "#1d2e24" }, horzLines: { color: "#23372a" } },
      rightPriceScale: { borderColor: "#304535" }, timeScale: { borderColor: "#304535" },
      localization: { locale: "en-GB", priceFormatter: (price: number) => money(price, snapshot.quote.currency) },
    });
    const series = chart.addSeries(AreaSeries, { lineColor: "#81d8ad", topColor: "#81d8ad3d", bottomColor: "#81d8ad00", lineWidth: 2 });
    series.setData(snapshot.history.map((item) => ({ time: item.date, value: Number(item.close) })));
    chart.timeScale().fitContent();
    chart.subscribeCrosshairMove((event) => {
      const point = event.seriesData.get(series);
      setHover(point && "value" in point ? `${String(event.time)} · ${money(point.value, snapshot.quote.currency)}` : null);
    });
    return () => chart.remove();
  }, [snapshot]);
  return <><div className="chart-hover" role="status">{hover ?? `Historical closing prices · ${snapshot.quote.currency}`}</div><div ref={container} className="price-chart" role="img" aria-label={`${snapshot.asset.name} price history. Pan, zoom or inspect the accessible table below.`}/><a className="chart-credit" href="https://www.tradingview.com/" target="_blank" rel="noreferrer">Charts by TradingView</a></>;
}
