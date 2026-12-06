import { useState } from "react";
import { type Replay, useApi } from "../api";
import { Figures, Load, Page, Section, Segments } from "../components/ui";
import { day, rupees } from "../format";

const W = 760, H = 320, L = 64, R = 24, T = 14, B = 34;

type Policy = Replay["policies"][number];
const names: Record<string, string> = {
  last_year_growth: "Last year plus growth",
  mean_forecast: "Mean forecast",
  greedy: "Greedy by margin",
  newsvendor: "Newsvendor",
  milp_cvar: "Risk-limited optimiser",
};
// Colour follows the policy, not its rank. The two weakest baselines stay neutral.
const look: Record<string, { stroke: string; width: number; dash?: string }> = {
  milp_cvar: { stroke: "var(--series-1)", width: 3 },
  greedy: { stroke: "var(--series-2)", width: 2 },
  newsvendor: { stroke: "var(--series-3)", width: 2 },
  last_year_growth: { stroke: "var(--muted)", width: 1.8, dash: "2 4" },
  mean_forecast: { stroke: "var(--muted)", width: 1.8, dash: "7 4" },
};
const measures = {
  cumulative_profit: { label: "Cumulative profit", format: rupees },
  units_unsold: { label: "Units left unsold", format: (v: number) => Math.round(v).toLocaleString("en-IN") },
  capital_committed: { label: "Capital committed", format: rupees },
} as const;
type Measure = keyof typeof measures;

function Chart({ replay, measure }: { replay: Replay; measure: Measure }) {
  const [hover, setHover] = useState<number>();
  const { weeks, policies } = replay;
  const value = (week: number, policy: Policy) => weeks[week].policies[policy][measure];
  const values = policies.flatMap((p) => weeks.map((_, i) => value(i, p)));
  const low = Math.min(0, ...values), high = Math.max(...values, 1) * 1.08;
  const x = (i: number) => L + (i / (weeks.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - low) / (high - low)) * (H - T - B);
  const ticks = Array.from({ length: 5 }, (_, i) => low + ((high - low) * i) / 4);
  const format = measures[measure].format;
  const path = (policy: Policy) => weeks.map((_, i) => `${i ? "L" : "M"}${x(i)},${y(value(i, policy))}`).join("");
  const firstEvent = weeks.findIndex((w) => w.events.length > 0);
  const event = firstEvent >= 0 ? weeks[firstEvent].events[0] : undefined;
  const order = [...policies].sort((a, b) => (a === "milp_cvar" ? 1 : b === "milp_cvar" ? -1 : 0));

  return (
    <figure className="chart">
      <ul className="legend">
        {policies.map((p) => (
          <li key={p}>
            <svg className="key" width="22" height="8" aria-hidden="true">
              <line x1="0" x2="22" y1="4" y2="4" stroke={look[p].stroke} strokeWidth={look[p].width} strokeDasharray={look[p].dash} />
            </svg>
            {names[p] ?? p}
          </li>
        ))}
      </ul>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${measures[measure].label} by week for each policy`}
        onPointerLeave={() => setHover(undefined)}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const px = ((e.clientX - box.left) / box.width) * W;
          setHover(Math.max(0, Math.min(weeks.length - 1, Math.round(((px - L) / (W - L - R)) * (weeks.length - 1)))));
        }}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end">{format(t)}</text>
          </g>
        ))}
        {weeks.map((w, i) => i % 3 === 0 && (
          <text key={w.week_start} x={x(i)} y={H - 12} textAnchor="middle">
            {new Date(`${w.week_start}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}
          </text>
        ))}
        {event && (
          <g>
            <line x1={x(firstEvent)} x2={x(firstEvent)} y1={T} y2={H - B} stroke="var(--bad)" strokeWidth="1.2" strokeDasharray="3 3" />
            <text x={x(firstEvent) + 6} y={T + 10}>Disruption at {event.destination}, announced {new Date(`${event.announced_at}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</text>
          </g>
        )}
        {order.map((p) => (
          <path key={p} d={path(p)} fill="none" stroke={look[p].stroke} strokeWidth={look[p].width}
            strokeDasharray={look[p].dash} strokeLinejoin="round" strokeLinecap="round" />
        ))}
        {hover !== undefined && <line className="cursor" x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} />}
        {hover !== undefined && policies.map((p) => (
          <circle key={p} cx={x(hover)} cy={y(value(hover, p))} r="4" fill={look[p].stroke} stroke="var(--surface)" strokeWidth="2" />
        ))}
      </svg>
      <figcaption aria-live="polite">
        {hover === undefined
          ? "Week by week from the planning date. Point at the chart for values."
          : `Week of ${day(weeks[hover].week_start)}: ${[...policies].sort((a, b) => value(hover, b) - value(hover, a))
              .map((p) => `${names[p] ?? p} ${format(value(hover, p))}`).join(", ")}`}
      </figcaption>
      <details>
        <summary>Show as table</summary>
        <div className="scroll"><table>
          <thead><tr><th>Week of</th>{policies.map((p) => <th key={p} className="num">{names[p] ?? p}</th>)}</tr></thead>
          <tbody>{weeks.map((w, i) => (
            <tr key={w.week_start}><td>{day(w.week_start)}</td>
              {policies.map((p) => <td key={p} className="num">{format(value(i, p))}</td>)}</tr>
          ))}</tbody>
        </table></div>
      </details>
    </figure>
  );
}

export function ReplayPage() {
  const { data, error, reload } = useApi<Replay>("/replay");
  const [measure, setMeasure] = useState<Measure>("cumulative_profit");
  return (
    <Page title="Season replay" eyebrow="Evidence"
      lead="Five buying policies run through the same simulated season. Profit is counted over what free sale would have earned.">
      <Load data={data} error={error} retry={reload}>
        {(replay) => {
          const last = replay.weeks[replay.weeks.length - 1].policies;
          const mine = last.milp_cvar, base = last.greedy;
          const best = replay.policies.filter((p) => p !== "milp_cvar")
            .reduce((a, b) => (last[a].cumulative_profit >= last[b].cumulative_profit ? a : b));
          return (
            <>
              <div className="notice" role="note">
                <b>Simulated.</b> {replay.note.replace(/^SYNTHETIC\.\s*/, "")} Seed {replay.seed}, planned on {day(replay.planning_date)}. This is not TBO data,
                and one simulated season is a demonstration, not a forecast of results.
              </div>
              <Figures items={[
                { label: "Optimiser profit", value: rupees(mine.cumulative_profit), tone: "good", note: "Cumulative, end of season" },
                { label: `Next best: ${names[best] ?? best}`, value: rupees(last[best].cumulative_profit),
                  note: `Optimiser is ${rupees(mine.cumulative_profit - last[best].cumulative_profit)} ahead` },
                { label: "Capital committed", value: rupees(mine.capital_committed), note: `Greedy: ${rupees(base.capital_committed)}` },
                { label: "Units unsold", value: String(Math.round(mine.units_unsold)), note: `of ${Math.round(mine.units_released + mine.units_unsold + mine.units_held)} bought` },
              ]} />
              <Section title="Policies through the season"
                aside={<Segments label="Measure" value={measure} onChange={setMeasure}
                  options={(Object.keys(measures) as Measure[]).map((m) => [m, measures[m].label])} />}>
                <Chart replay={replay} measure={measure} />
              </Section>
              <Section flush title="End of season" note="Released lots go back to free sale on the release rule in the plan.">
                <div className="scroll"><table>
                  <thead><tr><th>Policy</th><th className="num">Profit</th><th className="num">Capital committed</th>
                    <th className="num">Units released</th><th className="num">Units unsold</th></tr></thead>
                  <tbody>{[...replay.policies].sort((a, b) => last[b].cumulative_profit - last[a].cumulative_profit).map((p) => (
                    <tr key={p}><td>{names[p] ?? p}</td><td className="num">{rupees(last[p].cumulative_profit)}</td>
                      <td className="num">{rupees(last[p].capital_committed)}</td>
                      <td className="num">{Math.round(last[p].units_released)}</td>
                      <td className="num">{Math.round(last[p].units_unsold)}</td></tr>
                  ))}</tbody>
                </table></div>
              </Section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
