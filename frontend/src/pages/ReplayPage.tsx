import { useState } from "react";
import { type Replan, type Replay, useApi } from "../api";
import { BarList, TableView, Tooltip, usePointer } from "../components/charts";
import { Figures, Load, Notice, Page, Section, Segments, SourceTag } from "../components/ui";
import { day, niceTicks, rupees, rupeesShort } from "../format";

const W = 1100, H = 320, L = 60, R = 20, T = 14, B = 28;

type Policy = Replay["policies"][number];
const names: Record<string, string> = {
  last_year_growth: "Last year plus growth",
  mean_forecast: "Mean forecast",
  greedy: "Greedy by margin",
  newsvendor: "Newsvendor",
  milp_cvar: "Risk-limited optimiser",
  milp_cvar_weekly_topup: "Optimiser with weekly top-ups",
};
// Colour follows the policy, not its rank. The two weakest baselines stay neutral.
const look: Record<string, { stroke: string; width: number; dash?: string }> = {
  milp_cvar: { stroke: "var(--series-1)", width: 2.5 },
  greedy: { stroke: "var(--series-2)", width: 2 },
  newsvendor: { stroke: "var(--series-3)", width: 2 },
  last_year_growth: { stroke: "var(--faint)", width: 1.6, dash: "2 4" },
  mean_forecast: { stroke: "var(--faint)", width: 1.6, dash: "7 4" },
  milp_cvar_weekly_topup: { stroke: "var(--series-4)", width: 2, dash: "6 3" },
};
const count = (v: number) => Math.round(v).toLocaleString("en-IN");
const measures = {
  cumulative_profit: { label: "Cumulative profit", format: rupees, axis: rupeesShort },
  units_unsold: { label: "Units left unsold", format: count, axis: count },
  capital_committed: { label: "Capital committed", format: rupees, axis: rupeesShort },
} as const;
type Measure = keyof typeof measures;
const short = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

function Chart({ replay, measure }: { replay: Replay; measure: Measure }) {
  const [hover, setHover] = useState<number>();
  const { ref, at } = usePointer<HTMLDivElement>();
  const { weeks, policies } = replay;
  const value = (week: number, policy: Policy) => weeks[week].policies[policy][measure];
  const values = policies.flatMap((p) => weeks.map((_, i) => value(i, p)));
  const ticks = niceTicks(Math.min(0, ...values), Math.max(...values, 1));
  const low = ticks[0], high = ticks[ticks.length - 1];
  const x = (i: number) => L + (i / (weeks.length - 1)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - low) / (high - low)) * (H - T - B);
  const { format, axis } = measures[measure];
  const path = (policy: Policy) => weeks.map((_, i) => `${i ? "L" : "M"}${x(i)},${y(value(i, policy))}`).join("");
  const firstEvent = weeks.findIndex((w) => w.events.length > 0);
  const event = firstEvent >= 0 ? weeks[firstEvent].events[0] : undefined;
  const order = [...policies].sort((a, b) => (a === "milp_cvar" ? 1 : b === "milp_cvar" ? -1 : 0));
  const box = ref.current;
  const end = weeks.length - 1;

  return (
    <figure className="chart" ref={ref}>
      <ul className="legend" style={{ marginBottom: 12 }}>
        {policies.map((p) => (
          <li key={p}>
            <svg className="key" width="20" height="8" aria-hidden="true">
              <line x1="0" x2="20" y1="4" y2="4" stroke={look[p].stroke} strokeWidth={look[p].width} strokeDasharray={look[p].dash} strokeLinecap="round" />
            </svg>
            {names[p] ?? p}
          </li>
        ))}
      </ul>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${measures[measure].label} by week for each policy`}
        onPointerLeave={() => setHover(undefined)}
        onPointerMove={(e) => {
          const p = at(e);
          const px = (p.x / p.width) * W;
          setHover(Math.max(0, Math.min(end, Math.round(((px - L) / (W - L - R)) * end))));
        }}>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "baseline" : "grid"} x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end">{axis(t)}</text>
          </g>
        ))}
        {weeks.map((w, i) => i % 3 === 0 && <text key={w.week_start} x={x(i)} y={H - 6} textAnchor="middle">{short(w.week_start)}</text>)}
        {event && (
          <g>
            <line x1={x(firstEvent)} x2={x(firstEvent)} y1={T} y2={H - B} stroke="var(--bad)" strokeWidth="1.2" strokeDasharray="3 3" />
            <rect x={x(firstEvent) + 6} y={T} width={Math.min(300, 14 + event.destination.length * 6.5 + 150)} height="20" rx="6" fill="var(--bad-soft)" />
            <text x={x(firstEvent) + 14} y={T + 14} style={{ fill: "var(--bad-ink)", fontWeight: 500 }}>Disruption at {event.destination}, announced {short(event.announced_at)}</text>
          </g>
        )}
        {order.map((p) => (
          <path key={p} d={path(p)} fill="none" stroke={look[p].stroke} strokeWidth={look[p].width}
            strokeDasharray={look[p].dash} strokeLinejoin="round" strokeLinecap="round" />
        ))}
        {hover === undefined && <circle cx={x(end)} cy={y(value(end, "milp_cvar" as Policy))} r="4.5" fill="var(--series-1)" stroke="var(--surface)" strokeWidth="2" />}
        {hover !== undefined && <line className="cursor" x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} />}
        {hover !== undefined && policies.map((p) => (
          <circle key={p} cx={x(hover)} cy={y(value(hover, p))} r="4" fill={look[p].stroke} stroke="var(--surface)" strokeWidth="2" />
        ))}
      </svg>
      {hover !== undefined && box && <Tooltip tip={{
        x: (x(hover) / W) * box.clientWidth, y: 40 + (T / H) * (box.clientWidth * H / W) + 60, side: hover > end * 0.6 ? "left" : "right",
        title: `Week of ${day(weeks[hover].week_start)}`,
        rows: [...policies].sort((a, b) => value(hover, b) - value(hover, a)).map((p) => ({ label: names[p] ?? p, value: format(value(hover, p)), color: look[p].stroke })),
      }} />}
      <div className="chart-foot">
        <figcaption>Week by week from the planning date. Point at the chart for values.</figcaption>
        <TableView>
          <table>
            <thead><tr><th>Week of</th>{policies.map((p) => <th key={p} className="num">{names[p] ?? p}</th>)}</tr></thead>
            <tbody>{weeks.map((w, i) => (
              <tr key={w.week_start}><td>{day(w.week_start)}</td>
                {policies.map((p) => <td key={p} className="num">{format(value(i, p))}</td>)}</tr>
            ))}</tbody>
          </table>
        </TableView>
      </div>
    </figure>
  );
}

function Replanning() {
  const { data } = useApi<Replan>("/replan");
  if (!data?.gain_ci95) return null;
  return (
    <Notice>
      <b>Does re-planning each week pay?</b> Not here. Across {data.units.length} plans the mean gain was {rupees(data.mean_gain_true_expected_profit ?? 0)}{" "}
      (95% interval {rupees(data.gain_ci95[0])} to {rupees(data.gain_ci95[1])}), not distinguishable from zero: the first plan already spends the budget.
    </Notice>
  );
}

export function ReplayPage() {
  const { data, error, reload } = useApi<Replay>("/replay");
  const [measure, setMeasure] = useState<Measure>("cumulative_profit");
  return (
    <Page title="Season replay" tag={<SourceTag source={data?.synthetic === false ? "uploaded" : "synthetic"} />}
      lead="Buying policies run through the same modelled season. Profit is counted over what free sale would have earned.">
      <Load data={data} error={error} retry={reload}>
        {(replay) => {
          const last = replay.weeks[replay.weeks.length - 1].policies;
          const mine = last.milp_cvar, base = last.greedy;
          const best = replay.policies.filter((p) => !p.startsWith("milp_cvar"))
            .reduce((a, b) => (last[a].cumulative_profit >= last[b].cumulative_profit ? a : b));
          const ranked = [...replay.policies].sort((a, b) => last[b].cumulative_profit - last[a].cumulative_profit);
          return (
            <>
              <Notice>
                <b>Modelled season.</b> One season shows how the policies compare; it is not a forecast of results.
                <details className="howto">
                  <summary>How this replay counts profit</summary>
                  <p>Profit is what each policy earns over free sale, counted in the travel week. Unsold units go back on the release rule in the plan. Planned on {day(replay.planning_date)}.</p>
                </details>
              </Notice>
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
              <Replanning />
              <div className="grid-2">
                <Section title="End-of-season profit" note="Above free sale, by policy">
                  <BarList format={rupees} series={[{ key: "v", label: "Profit", color: "var(--series-1)" }]}
                    rows={ranked.map((p) => ({ key: p, label: names[p] ?? p, badge: p === "milp_cvar" ? "In use" : undefined, values: { v: last[p].cumulative_profit } }))} />
                </Section>
                <Section flush title="End of season" note="Released lots go back to free sale on the release rule in the plan.">
                  <div className="scroll"><table>
                    <thead><tr><th>Policy</th><th className="num">Capital</th><th className="num">Released</th><th className="num">Unsold</th></tr></thead>
                    <tbody>{ranked.map((p) => (
                      <tr key={p} className={p === "milp_cvar" ? "current" : undefined}><td>{names[p] ?? p}</td>
                        <td className="num">{rupees(last[p].capital_committed)}</td>
                        <td className="num">{Math.round(last[p].units_released)}</td>
                        <td className="num">{Math.round(last[p].units_unsold)}</td></tr>
                    ))}</tbody>
                  </table></div>
                </Section>
              </div>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
