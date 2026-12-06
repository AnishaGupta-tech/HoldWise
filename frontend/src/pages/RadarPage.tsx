import { useState } from "react";
import { type OpportunityMap, useApi } from "../api";
import { Figures, Load, Page, Section, Segments } from "../components/ui";

function shade(pressure: number): string {
  const strength = Math.min(Math.abs(pressure - 1) / 0.35, 1) * 78;
  const pole = pressure >= 1 ? "var(--hot)" : "var(--cool)";
  return `color-mix(in oklab, ${pole} ${strength.toFixed(0)}%, var(--neutral))`;
}

const week = (value: string) => new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export function RadarPage() {
  const [product, setProduct] = useState<"hotel" | "air">("hotel");
  const { data, error, reload } = useApi<OpportunityMap>(`/opportunities?product=${product}`);
  return (
    <Page title="Opportunity radar" eyebrow="Discover" lead="Where demand is expected to outrun bookable supply"
      actions={<Segments label="Product" value={product} onChange={setProduct} options={[["hotel", "Hotels"], ["air", "Air"]]} />}>
      <Load data={data?.product === product ? data : undefined} error={error} retry={reload}>
        {(map) => {
          const weeks = [...new Set(map.cells.map((c) => c.week_start))].sort();
          const places = [...new Set(map.cells.map((c) => c.destination))];
          const ranked = [...map.cells].sort((a, b) => b.pressure - a.pressure);
          const tight = map.cells.filter((c) => c.pressure > 1).length;
          const peak = ranked[0];
          const soft = ranked[ranked.length - 1];
          return (
            <>
              <Figures items={[
                { label: "Weeks where demand exceeds supply", value: `${tight} of ${map.cells.length}` },
                { label: "Tightest", value: peak?.destination ?? "–", note: peak && `${peak.pressure.toFixed(2)} in week of ${week(peak.week_start)}`, tone: "risk" },
                { label: "Softest", value: soft?.destination ?? "–", note: soft && `${soft.pressure.toFixed(2)} in week of ${week(soft.week_start)}` },
              ]} />
              <Section title="Demand pressure by week" note="Median demand divided by bookable supply. 1.00 is balanced."
                aside={<ul className="legend">
                  <li><i style={{ background: shade(0.65) }} />Surplus</li>
                  <li><i style={{ background: shade(1) }} />Balanced</li>
                  <li><i style={{ background: shade(1.35) }} />Shortage</li>
                </ul>}>
                <div className="scroll">
                  <table className="heat">
                    <thead><tr><th>Week of</th>{weeks.map((w) => <th key={w}>{week(w)}</th>)}</tr></thead>
                    <tbody>{places.map((place) => (
                      <tr key={place}><th scope="row">{place}</th>{weeks.map((w) => {
                        const cell = map.cells.find((c) => c.destination === place && c.week_start === w);
                        return <td key={w} style={cell && { background: shade(cell.pressure) }}
                          title={cell && `${place}, week of ${week(w)}: ${cell.pressure.toFixed(2)}`}>{cell?.pressure.toFixed(2) ?? "–"}</td>;
                      })}</tr>
                    ))}</tbody>
                  </table>
                </div>
              </Section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
