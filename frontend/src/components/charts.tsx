import { type ReactNode, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { niceTicks } from "../format";
import { Icon } from "./brand";

/* ───────────── Tooltip ───────────── */

export type TipRow = { label: string; value: string; color?: string };
export type Tip = { x: number; y: number; title: ReactNode; rows: TipRow[]; side?: "top" | "right" | "left" };

export function Tooltip({ tip }: { tip?: Tip }) {
  if (!tip) return null;
  return (
    <div className={`tooltip ${tip.side && tip.side !== "top" ? tip.side : ""}`} style={{ left: tip.x, top: tip.y }} role="presentation">
      <b>{tip.title}</b>
      {tip.rows.map((r) => (
        <div className="row" key={r.label}><span>{r.color && <i style={{ background: r.color }} />}{r.label}</span><em>{r.value}</em></div>
      ))}
    </div>
  );
}

/** Where the pointer is, relative to a container, for placing a tooltip. */
export function usePointer<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const at = (event: { clientX: number; clientY: number }) => {
    const box = ref.current!.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top, width: box.width };
  };
  return { ref, at };
}

export function TableView({ children }: { children: ReactNode }) {
  return (
    <details className="table-view">
      <summary><Icon name="chevron" size={13} />Show as table</summary>
      <div className="scroll">{children}</div>
    </details>
  );
}

/* ───────────── Donut ───────────── */

export type Slice = { key: string; label: string; value: number; color: string };

function arc(cx: number, cy: number, r: number, r0: number, a0: number, a1: number) {
  const large = a1 - a0 > Math.PI ? 1 : 0;
  const p = (rad: number, a: number) => `${cx + rad * Math.cos(a)},${cy + rad * Math.sin(a)}`;
  return `M${p(r, a0)}A${r},${r} 0 ${large} 1 ${p(r, a1)}L${p(r0, a1)}A${r0},${r0} 0 ${large} 0 ${p(r0, a0)}Z`;
}

export function Donut({ slices, total, center, format }: {
  slices: Slice[]; total?: number; center: { value: string; label: string }; format: (v: number) => string;
}) {
  const [on, setOn] = useState<string>();
  const sum = total ?? slices.reduce((t, s) => t + s.value, 0);
  let angle = 0;
  const shapes = slices.filter((s) => s.value > 0).map((s) => {
    const sweep = (s.value / (sum || 1)) * Math.PI * 2;
    const a0 = angle, a1 = angle + Math.max(sweep - 0.0001, 0.0001);
    angle += sweep;
    return { ...s, d: arc(90, 90, 88, 62, a0, a1) };
  });
  const active = slices.find((s) => s.key === on);
  const pct = (v: number) => `${Math.round((v / (sum || 1)) * 100)}%`;
  return (
    <div className="donut">
      <div className="donut-svg">
        <svg viewBox="0 0 180 180" role="img" aria-label={slices.map((s) => `${s.label} ${format(s.value)}`).join(", ")}>
          <circle cx="90" cy="90" r="75" fill="none" stroke="var(--surface-3)" strokeWidth="26" />
          {shapes.map((s) => (
            <path key={s.key} d={s.d} fill={s.color} stroke="var(--surface)" strokeWidth="2" strokeLinejoin="round"
              className={on && on !== s.key ? "dim" : undefined}
              onPointerEnter={() => setOn(s.key)} onPointerLeave={() => setOn(undefined)} />
          ))}
        </svg>
        <div className="donut-center">
          <b>{active ? format(active.value) : center.value}</b>
          <small>{active ? active.label : center.label}</small>
        </div>
      </div>
      <ul className="donut-legend">
        {slices.map((s) => (
          <li key={s.key} className={on === s.key ? "on" : undefined} onPointerEnter={() => setOn(s.key)} onPointerLeave={() => setOn(undefined)}>
            <i style={{ background: s.color }} /><span>{s.label}</span><em>{format(s.value)}</em><small>{pct(s.value)}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ───────────── Horizontal bar list ───────────── */

export type BarSeries = { key: string; label: string; color: string };
export type BarRow = { key: string; label: ReactNode; sub?: string; to?: string; values: Record<string, number>; badge?: string };

export function BarList({ rows, series, format, title }: {
  rows: BarRow[]; series: BarSeries[]; format: (v: number) => string; title?: (row: BarRow) => string;
}) {
  const top = Math.max(1, ...rows.flatMap((r) => series.map((s) => Math.abs(r.values[s.key] ?? 0))));
  const { ref, at } = usePointer<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>();
  return (
    <div className="chart" ref={ref} onPointerLeave={() => setTip(undefined)}>
      <ul className="barlist">
        {rows.map((r) => (
          <li key={r.key} onPointerMove={(e) => {
            const p = at(e);
            setTip({ x: p.x, y: p.y, side: p.x > p.width * 0.6 ? "left" : "right", title: title ? title(r) : String(r.label),
              rows: series.map((s) => ({ label: s.label, value: format(r.values[s.key] ?? 0), color: s.color })) });
          }}>
            <span className="name">{r.to ? <Link to={r.to}>{r.label}</Link> : r.label}{r.badge && <span className="chosen">{r.badge}</span>}{r.sub && <small>{r.sub}</small>}</span>
            <div className="tracks">
              {series.map((s) => {
                const v = r.values[s.key] ?? 0;
                return (
                  <span className="track" key={s.key}>
                    <i style={{ width: `calc((100% - 76px) * ${Math.abs(v) / top})`, background: s.color }} />
                    <em>{format(v)}</em>
                  </span>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
      <Tooltip tip={tip} />
    </div>
  );
}

/* ───────────── Segmented stack ───────────── */

export function StackBar({ parts, total }: { parts: { key: string; label: string; value: number; color: string; display?: string }[]; total?: number }) {
  const sum = total ?? parts.reduce((t, p) => t + p.value, 0);
  return (
    <div>
      <div className="stackbar" role="img" aria-label={parts.map((p) => `${p.label}: ${p.display ?? p.value}`).join(", ")}>
        {parts.filter((p) => p.value > 0).map((p) => (
          <span key={p.key} title={`${p.label}: ${p.display ?? p.value}`} style={{ width: `${(p.value / (sum || 1)) * 100}%`, background: p.color }} />
        ))}
      </div>
      <div className="stack-legend">
        {parts.map((p) => <span key={p.key}><i style={{ background: p.color }} />{p.label} <b>{p.display ?? p.value}</b></span>)}
      </div>
    </div>
  );
}

/* ───────────── Bullet: booked against the expected range ───────────── */

export function Bullet({ units, low, mid, high, booked, color }: { units: number; low: number; mid: number; high: number; booked: number; color: string }) {
  const top = Math.max(units, high, booked, 1);
  const at = (v: number) => `${(v / top) * 100}%`;
  return (
    <span className="bullet" role="img" aria-label={`${booked} booked; ${low} to ${high} expected by now`}>
      <span className="track" />
      <span className="range" style={{ left: at(low), width: `${((high - low) / top) * 100}%` }} />
      <span className="mid" style={{ left: at(mid) }} />
      <span className="mark" style={{ left: at(booked), background: color }} />
    </span>
  );
}

/* ───────────── Vertical columns with optional 10–90% whiskers ───────────── */

export type Column = { key: string; label: string; sub?: string; value: number; low?: number; high?: number; highlight?: boolean };

export function Columns({ data, format, axisFormat, valueLabel, height = 260 }: {
  data: Column[]; format: (v: number) => string; axisFormat: (v: number) => string; valueLabel: string; height?: number;
}) {
  const W = 760, H = height, L = 58, R = 12, T = 16, B = 30;
  const { ref, at } = usePointer<HTMLDivElement>();
  const [hover, setHover] = useState<number>();
  const all = data.flatMap((d) => [d.value, d.low ?? d.value, d.high ?? d.value]);
  const ticks = niceTicks(Math.min(0, ...all), Math.max(...all, 1));
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const slot = (W - L - R) / data.length;
  const bw = Math.min(28, slot * 0.56);
  const cx = (i: number) => L + slot * (i + 0.5);
  const zero = y(0);
  const bar = (i: number, v: number) => {
    const x0 = cx(i) - bw / 2, x1 = x0 + bw, top = y(v), r = Math.min(4, Math.abs(zero - top));
    if (v >= 0) return `M${x0},${zero}V${top + r}Q${x0},${top} ${x0 + r},${top}H${x1 - r}Q${x1},${top} ${x1},${top + r}V${zero}Z`;
    return `M${x0},${zero}V${top - r}Q${x0},${top} ${x0 + r},${top}H${x1 - r}Q${x1},${top} ${x1},${top - r}V${zero}Z`;
  };
  const d = hover === undefined ? undefined : data[hover];
  return (
    <div className="chart" ref={ref}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${valueLabel} by ${data.map((c) => c.label).join(", ")}`}
        onPointerLeave={() => setHover(undefined)}
        onPointerMove={(e) => {
          const p = at(e);
          const i = Math.floor((((p.x / p.width) * W) - L) / slot);
          setHover(i >= 0 && i < data.length ? i : undefined);
        }}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 10} y={y(t) + 4} textAnchor="end">{axisFormat(t)}</text>
          </g>
        ))}
        {data.map((c, i) => (
          <g key={c.key}>
            {hover === i && <rect x={L + slot * i + 2} y={T} width={slot - 4} height={H - T - B} rx="6" fill="var(--surface-2)" />}
            <path d={bar(i, c.value)} fill={c.highlight ? "var(--series-1)" : "var(--series-neutral)"} opacity={hover === undefined || hover === i ? 1 : 0.55} />
            {c.low != null && c.high != null && (
              <g stroke="var(--ink-2)" strokeWidth="1.25" opacity=".7">
                <line x1={cx(i)} x2={cx(i)} y1={y(c.low)} y2={y(c.high)} />
                <line x1={cx(i) - 5} x2={cx(i) + 5} y1={y(c.low)} y2={y(c.low)} />
                <line x1={cx(i) - 5} x2={cx(i) + 5} y1={y(c.high)} y2={y(c.high)} />
              </g>
            )}
            <text x={cx(i)} y={H - 10} textAnchor="middle" style={c.highlight ? { fill: "var(--ink)", fontWeight: 600 } : undefined}>{c.label}</text>
          </g>
        ))}
      </svg>
      {d && hover !== undefined && <Tooltip tip={{
        x: (cx(hover) / W) * (ref.current?.clientWidth ?? W), y: (y(Math.max(d.value, d.high ?? d.value, 0)) / H) * (ref.current?.clientHeight ?? H),
        title: <>{d.label}{d.sub && <> · {d.sub}</>}</>,
        rows: [{ label: valueLabel, value: format(d.value), color: d.highlight ? "var(--series-1)" : "var(--series-neutral)" },
          ...(d.low != null ? [{ label: "10th percentile", value: format(d.low) }] : []),
          ...(d.high != null ? [{ label: "90th percentile", value: format(d.high) }] : [])],
      }} />}
    </div>
  );
}

/* ───────────── Dumbbell: before → after per row ───────────── */

export type Dumb = { key: string; label: string; sub?: string; to?: string; before: number; after: number };

export function Dumbbell({ rows, format, axisFormat, beforeLabel, afterLabel }: {
  rows: Dumb[]; format: (v: number) => string; axisFormat: (v: number) => string; beforeLabel: string; afterLabel: string;
}) {
  const W = 760, L = 190, R = 20, T = 26, row = 32, H = T + rows.length * row + 8;
  const { ref, at } = usePointer<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>();
  const vals = rows.flatMap((r) => [r.before, r.after]);
  const ticks = niceTicks(Math.min(0, ...vals), Math.max(0, ...vals));
  const lo = ticks[0], hi = ticks[ticks.length - 1];
  const x = (v: number) => L + ((v - lo) / (hi - lo || 1)) * (W - L - R);
  return (
    <div className="chart" ref={ref} onPointerLeave={() => setTip(undefined)}>
      <ul className="legend" style={{ marginBottom: 8 }}>
        <li><i style={{ background: "var(--series-neutral)", borderRadius: "50%" }} />{beforeLabel}</li>
        <li><i style={{ background: "var(--series-2)", borderRadius: "50%" }} />{afterLabel}</li>
      </ul>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${beforeLabel} and ${afterLabel} per position`}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={x(t)} x2={x(t)} y1={T - 6} y2={H - 4} />
            <text x={x(t)} y={T - 12} textAnchor="middle">{axisFormat(t)}</text>
          </g>
        ))}
        {rows.map((r, i) => {
          const cy = T + i * row + row / 2;
          return (
            <g key={r.key} onPointerMove={(e) => {
              const p = at(e);
              setTip({ x: p.x, y: p.y, side: p.x > p.width * 0.6 ? "left" : "right", title: r.sub ? `${r.label} · ${r.sub}` : r.label, rows: [
                { label: beforeLabel, value: format(r.before), color: "var(--series-neutral)" },
                { label: afterLabel, value: format(r.after), color: "var(--series-2)" },
                { label: "Change", value: `${r.after - r.before >= 0 ? "+" : "−"}${format(Math.abs(r.after - r.before))}` },
              ] });
            }}>
              <rect x={0} y={cy - row / 2} width={W} height={row} fill="transparent" />
              <text x={0} y={cy + 4} style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 500 }}>{r.label.length > 22 ? `${r.label.slice(0, 21)}…` : r.label}{r.sub && <tspan style={{ fill: "var(--muted)", fontWeight: 400 }}> {r.sub}</tspan>}</text>
              <line x1={x(r.before)} x2={x(r.after)} y1={cy} y2={cy} stroke="var(--axis)" strokeWidth="2.5" strokeLinecap="round" />
              <circle cx={x(r.before)} cy={cy} r="5" fill="var(--series-neutral)" stroke="var(--surface)" strokeWidth="2" />
              <circle cx={x(r.after)} cy={cy} r="5.5" fill="var(--series-2)" stroke="var(--surface)" strokeWidth="2" />
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}
