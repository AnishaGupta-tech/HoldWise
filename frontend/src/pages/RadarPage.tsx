import { useState } from "react";
import { type OpportunityMap, useApi } from "../api";
import { BarList, type Tip, Tooltip, usePointer } from "../components/charts";
import { Figures, Load, Page, Section, Segments, SelectFilter, SourceTag } from "../components/ui";

type Cell = OpportunityMap["cells"][number];

/** Seven steps, blue (surplus) to neutral (balanced) to red (shortage); safe for colour-blind readers. */
const steps: { below: number; label: string; fill: string; ink?: string }[] = [
  { below: 0.8, label: "under 0.80", fill: "#2166ac", ink: "#fff" },
  { below: 0.9, label: "0.80–0.90", fill: "#7fb6d9" },
  { below: 0.97, label: "0.90–0.97", fill: "#cfe4f1" },
  { below: 1.03, label: "balanced", fill: "#f3f2ef" },
  { below: 1.1, label: "1.03–1.10", fill: "#fddcc4" },
  { below: 1.25, label: "1.10–1.25", fill: "#f2956b" },
  { below: Infinity, label: "1.25 and over", fill: "#b2182b", ink: "#fff" },
];

function shade(pressure: number) {
  const step = steps.find((s) => pressure < s.below) ?? steps[steps.length - 1];
  return { background: step.fill, color: step.ink ?? "var(--ink)" };
}

const week = (value: string) => new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const risk = (c?: { sellout_risk?: number | null }) => (c?.sellout_risk == null ? "" : `${Math.round(c.sellout_risk * 100)}%`);

function Heatmap({ map }: { map: OpportunityMap }) {
  const weeks = [...new Set(map.cells.map((c) => c.week_start))].sort();
  const places = [...new Set(map.cells.map((c) => c.destination))];
  const { ref, at } = usePointer<HTMLDivElement>();
  const [tip, setTip] = useState<Tip>();
  const show = (e: React.PointerEvent, cell: Cell) => {
    const p = at(e);
    setTip({ x: p.x, y: p.y, title: `${cell.destination} · week of ${week(cell.week_start)}`, rows: [
      { label: "Demand ÷ supply", value: cell.pressure.toFixed(2) },
      ...(cell.sellout_risk != null ? [{ label: "Sell-out risk", value: risk(cell) }] : []),
      { label: "Reading", value: cell.pressure > 1.05 ? "Shortage" : cell.pressure < 0.95 ? "Surplus" : "Balanced" },
    ] });
  };
  return (
    <div className="chart scroll" ref={ref} onPointerLeave={() => setTip(undefined)}>
      <table className="heat">
        <thead><tr><th />{weeks.map((w) => <th key={w}>{week(w)}</th>)}</tr></thead>
        <tbody>{places.map((place) => (
          <tr key={place}><th scope="row">{place}</th>{weeks.map((w) => {
            const cell = map.cells.find((c) => c.destination === place && c.week_start === w);
            return <td key={w} style={cell ? shade(cell.pressure) : { background: "var(--surface-2)" }} onPointerMove={cell && ((e) => show(e, cell))}
              aria-label={cell && `${place}, week of ${week(w)}: pressure ${cell.pressure.toFixed(2)}${cell.sellout_risk == null ? "" : `, ${risk(cell)} sell-out risk`}`}>
              {cell?.pressure.toFixed(2) ?? "–"}{cell?.sellout_risk != null && <small className="risk-note">{risk(cell)}</small>}</td>;
          })}</tr>
        ))}</tbody>
      </table>
      <Tooltip tip={tip} />
    </div>
  );
}

export function RadarPage() {
  const [product, setProduct] = useState<"hotel" | "air">("hotel");
  const [place, setPlace] = useState("");
  const [show, setShow] = useState<"all" | "short">("all");
  const { data, error, reload } = useApi<OpportunityMap>(`/opportunities?product=${product}`);
  return (
    <Page title="Opportunity radar" tag={data && <SourceTag source={data.source} />} lead="Where demand is expected to outrun bookable supply, week by week."
      actions={<Segments label="Product" value={product} onChange={(next) => { setProduct(next); setPlace(""); }} options={[["hotel", "Hotels"], ["air", "Air"]]} />}>
      <Load data={data?.product === product ? data : undefined} error={error} retry={reload}>
        {(full) => {
          const short = new Set(full.cells.filter((c) => c.pressure > 1).map((c) => c.destination));
          const map = { ...full, cells: full.cells.filter((c) => (!place || c.destination === place) && (show === "all" || short.has(c.destination))) };
          const ranked = [...map.cells].sort((a, b) => b.pressure - a.pressure);
          const tight = map.cells.filter((c) => c.pressure > 1).length;
          const peak = ranked[0];
          const soft = ranked[ranked.length - 1];
          const risky = map.cells.filter((c) => c.sellout_risk != null)
            .sort((a, b) => (b.sellout_risk ?? 0) - (a.sellout_risk ?? 0))[0];
          const hasRisk = map.cells.some((c) => c.sellout_risk != null);
          return (
            <>
              <div className="toolbar">
                <SelectFilter label="Destination" all="All destinations" value={place} onChange={setPlace} options={full.cells.map((c) => c.destination)} />
                <Segments label="Rows" value={show} onChange={setShow} options={[["all", "All"], ["short", "With a shortage"]]} />
              </div>
              <Figures items={[
                { label: "Weeks with a shortage", value: `${tight} of ${map.cells.length}`, note: "Demand above bookable supply" },
                { label: "Tightest", value: peak?.destination ?? "–", note: peak && `${peak.pressure.toFixed(2)} in week of ${week(peak.week_start)}`, tone: "risk" },
                { label: "Softest", value: soft?.destination ?? "–", note: soft && `${soft.pressure.toFixed(2)} in week of ${week(soft.week_start)}` },
                ...(risky ? [{ label: "Highest sell-out risk", value: risky.destination, tone: "risk" as const,
                  note: `${risk(risky)} chance in week of ${week(risky.week_start)}` }] : []),
              ]} />
              <Section title="Demand pressure by week" note={hasRisk
                ? "Median demand divided by bookable supply; 1.00 is balanced. The small figure is the chance that at least one night that week sells out."
                : "Median demand divided by bookable supply. 1.00 is balanced."}
                aside={<div className="heat-scale"><span>Surplus</span>{steps.map((s) => <i key={s.label} title={s.label} style={{ background: s.fill }} />)}<span>Shortage</span></div>}>
                <Heatmap map={map} />
              </Section>
              <Section title="Tightest weeks" note="The ten destination-weeks where demand most outruns supply">
                <BarList format={(v) => v.toFixed(2)} title={(r) => String(r.label)}
                  series={[{ key: "p", label: "Demand ÷ supply", color: "var(--series-2)" }]}
                  rows={ranked.slice(0, 10).map((c) => ({ key: `${c.destination}-${c.week_start}`, label: c.destination, sub: `Week of ${week(c.week_start)}${c.sellout_risk != null ? ` · ${risk(c)} sell-out risk` : ""}`, values: { p: c.pressure } }))} />
              </Section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
