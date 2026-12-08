import { useState } from "react";
import type { PositionDetail } from "../api";
import { niceTicks } from "../format";
import { TableView, Tooltip, usePointer } from "./charts";

const W = 760, H = 300, L = 44, R = 16, T = 16, B = 30;

export function PaceChart({ pace, units }: { pace: PositionDetail["pace"]; units: number }) {
  const [hover, setHover] = useState<number>();
  const { ref, at: pointer } = usePointer<HTMLDivElement>();
  const points = [...pace].sort((a, b) => b.days_before - a.days_before);
  const ticks = niceTicks(0, Math.max(units, ...points.map((p) => p.forecast?.p90 ?? p.booked ?? 0), 1) * 1.05);
  const top = ticks[ticks.length - 1];
  const span = points[0].days_before || 1;
  const x = (days: number) => L + ((span - days) / span) * (W - L - R);
  const y = (value: number) => T + (1 - value / top) * (H - T - B);

  const booked = points.filter((p) => p.booked != null);
  const last = booked[booked.length - 1];
  const ahead = points.filter((p) => p.forecast);
  const anchor = last ? [{ days: last.days_before, low: last.booked!, mid: last.booked!, high: last.booked! }] : [];
  const future = [...anchor, ...ahead.map((p) => ({ days: p.days_before, low: p.forecast!.p10, mid: p.forecast!.p50, high: p.forecast!.p90 }))];
  const line = (list: [number, number][]) => list.map(([d, v], i) => `${i ? "L" : "M"}${x(d)},${y(v)}`).join("");
  const band = future.length
    ? line(future.map((f) => [f.days, f.high])) + [...future].reverse().map((f) => `L${x(f.days)},${y(f.low)}`).join("") + "Z"
    : "";
  const bookedLine = line(booked.map((p) => [p.days_before, p.booked!]));
  const bookedArea = booked.length ? `${bookedLine}L${x(last.days_before)},${y(0)}L${x(booked[0].days_before)},${y(0)}Z` : "";
  const at = hover === undefined ? undefined : points[hover];
  const value = (p: (typeof points)[number]) => p.booked ?? p.forecast?.p50 ?? 0;
  const box = ref.current;

  return (
    <figure className="chart" ref={ref}>
      <ul className="legend" style={{ marginBottom: 10 }}>
        {booked.length > 0 && <li><i className="key-solid" /> Booked</li>}
        <li><i className="key-dash" /> Median forecast</li>
        <li><i className="key-band" /> 10th to 90th percentile</li>
        <li><i className="key-units" /> Units to commit</li>
      </ul>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Bookings and demand forecast by days before travel"
        onPointerLeave={() => setHover(undefined)}
        onPointerMove={(event) => {
          const p = pointer(event);
          const px = (p.x / p.width) * W;
          let best = 0;
          points.forEach((q, i) => { if (Math.abs(x(q.days_before) - px) < Math.abs(x(points[best].days_before) - px)) best = i; });
          setHover(best);
        }}>
        <defs>
          <linearGradient id="booked-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="var(--series-1)" stopOpacity="0.22" />
            <stop offset="1" stopColor="var(--series-1)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end">{t}</text>
          </g>
        ))}
        {points.filter((_, i) => i % 2 === 0).map((p) => (
          <text key={p.days_before} x={x(p.days_before)} y={H - 8} textAnchor="middle">{p.days_before}d</text>
        ))}
        <path d={band} className="band" />
        {bookedArea && <path d={bookedArea} className="booked-area" />}
        <path d={line(future.map((f) => [f.days, f.mid]))} className="forecast" />
        <path d={bookedLine} className="booked" />
        {last && ahead.length > 0 && <g>
          <line className="asof" x1={x(last.days_before)} x2={x(last.days_before)} y1={T} y2={H - B} />
          <rect x={x(last.days_before) - 21} y={T - 2} width="42" height="17" rx="8.5" fill="var(--ink)" />
          <text x={x(last.days_before)} y={T + 10} textAnchor="middle" style={{ fill: "var(--surface)", fontWeight: 600, fontSize: 10.5 }}>Today</text>
        </g>}
        {units > 0 && <g>
          <line className="units" x1={L} x2={W - R} y1={y(units)} y2={y(units)} />
          <text x={W - R} y={y(units) - 6} textAnchor="end" style={{ fill: "var(--ink-2)", fontWeight: 500 }}>{units} units</text>
        </g>}
        {last && <circle cx={x(last.days_before)} cy={y(last.booked!)} r="4.5" fill="var(--series-1)" stroke="var(--surface)" strokeWidth="2" />}
        {at && <>
          <line className="cursor" x1={x(at.days_before)} x2={x(at.days_before)} y1={T} y2={H - B} />
          <circle cx={x(at.days_before)} cy={y(value(at))} r="4.5" fill="var(--series-1)" stroke="var(--surface)" strokeWidth="2" />
        </>}
      </svg>
      {at && box && <Tooltip tip={{
        x: (x(at.days_before) / W) * box.clientWidth, y: 34 + (y(at.forecast?.p90 ?? value(at)) / H) * (box.clientWidth * H / W),
        title: `${at.days_before} days before travel`,
        rows: at.forecast
          ? [{ label: "90th percentile", value: String(at.forecast.p90) }, { label: "Median", value: String(at.forecast.p50), color: "var(--series-1)" }, { label: "10th percentile", value: String(at.forecast.p10) }]
          : [{ label: "Booked", value: String(at.booked), color: "var(--series-1)" }],
      }} />}
      <div className="chart-foot">
        <figcaption>Days before travel. Point at the chart for values.</figcaption>
        <TableView>
          <table>
            <thead><tr><th>Days before</th><th className="num">Booked</th><th className="num">P10</th><th className="num">Median</th><th className="num">P90</th></tr></thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.days_before}><td>{p.days_before}</td><td className="num">{p.booked ?? ""}</td>
                  <td className="num">{p.forecast?.p10 ?? ""}</td><td className="num">{p.forecast?.p50 ?? ""}</td><td className="num">{p.forecast?.p90 ?? ""}</td></tr>
              ))}
            </tbody>
          </table>
        </TableView>
      </div>
    </figure>
  );
}
