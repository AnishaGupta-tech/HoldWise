import { useState } from "react";
import type { PositionDetail } from "../api";

const W = 760, H = 300, L = 48, R = 16, T = 12, B = 34;

export function PaceChart({ pace, units }: { pace: PositionDetail["pace"]; units: number }) {
  const [hover, setHover] = useState<number>();
  const points = [...pace].sort((a, b) => b.days_before - a.days_before);
  const top = Math.max(units, ...points.map((p) => p.forecast?.p90 ?? p.booked ?? 0), 1) * 1.12;
  const span = points[0].days_before || 1;
  const x = (days: number) => L + ((span - days) / span) * (W - L - R);
  const y = (value: number) => T + (1 - value / top) * (H - T - B);

  const booked = points.filter((p) => p.booked != null);
  const last = booked[booked.length - 1];
  const ahead = points.filter((p) => p.forecast);
  const anchor = last ? [{ days: last.days_before, low: last.booked!, mid: last.booked!, high: last.booked! }] : [];
  const future = [...anchor, ...ahead.map((p) => ({
    days: p.days_before, low: p.forecast!.p10, mid: p.forecast!.p50, high: p.forecast!.p90,
  }))];
  const line = (list: [number, number][]) => list.map(([d, v], i) => `${i ? "L" : "M"}${x(d)},${y(v)}`).join("");
  const band = future.length
    ? line(future.map((f) => [f.days, f.high])) +
      [...future].reverse().map((f) => `L${x(f.days)},${y(f.low)}`).join("") + "Z"
    : "";
  const rough = top / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, [1, 2, 5, 10].find((m) => m * power >= rough)! * power);
  const ticks = Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => i * step);
  const at = hover === undefined ? undefined : points[hover];

  return (
    <figure className="chart">
      <ul className="legend">
        {booked.length > 0 && <li><i className="key-solid" /> Booked</li>}
        <li><i className="key-dash" /> Median forecast</li>
        <li><i className="key-band" /> 10th to 90th percentile</li>
        <li><i className="key-units" /> Units to commit</li>
      </ul>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Bookings and demand forecast by days before travel"
        onPointerLeave={() => setHover(undefined)}
        onPointerMove={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          const px = ((event.clientX - box.left) / box.width) * W;
          let best = 0;
          points.forEach((p, i) => { if (Math.abs(x(p.days_before) - px) < Math.abs(x(points[best].days_before) - px)) best = i; });
          setHover(best);
        }}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end">{t}</text>
          </g>
        ))}
        {points.filter((_, i) => i % 2 === 0).map((p) => (
          <text key={p.days_before} x={x(p.days_before)} y={H - 12} textAnchor="middle">{p.days_before}</text>
        ))}
        <path d={band} className="band" />
        <path d={line(future.map((f) => [f.days, f.mid]))} className="forecast" />
        <path d={line(booked.map((p) => [p.days_before, p.booked!]))} className="booked" />
        {units > 0 && <line className="units" x1={L} x2={W - R} y1={y(units)} y2={y(units)} />}
        {at && <line className="cursor" x1={x(at.days_before)} x2={x(at.days_before)} y1={T} y2={H - B} />}
      </svg>
      <figcaption aria-live="polite">
        {at
          ? at.forecast
            ? `${at.days_before} days before travel: median ${at.forecast.p50}, range ${at.forecast.p10} to ${at.forecast.p90}`
            : `${at.days_before} days before travel: ${at.booked} booked`
          : "Days before travel. Point at the chart for values."}
      </figcaption>
      <details>
        <summary>Show as table</summary>
        <table>
          <thead><tr><th>Days before</th><th>Booked</th><th>P10</th><th>Median</th><th>P90</th></tr></thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.days_before}><td>{p.days_before}</td><td>{p.booked ?? ""}</td>
                <td>{p.forecast?.p10 ?? ""}</td><td>{p.forecast?.p50 ?? ""}</td><td>{p.forecast?.p90 ?? ""}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
