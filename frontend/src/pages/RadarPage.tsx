import { useState } from "react";
import { type OpportunityMap, useApi } from "../api";
import { Load, Page } from "../components/ui";

function shade(pressure: number): string {
  const strength = Math.min(Math.abs(pressure - 1) / 0.3, 1) * 70;
  const pole = pressure >= 1 ? "var(--hot)" : "var(--cool)";
  return `color-mix(in oklab, ${pole} ${strength.toFixed(0)}%, var(--neutral))`;
}

export function RadarPage() {
  const [product, setProduct] = useState<"hotel" | "air">("hotel");
  const { data, error, reload } = useApi<OpportunityMap>(`/opportunities?product=${product}`);
  return (
    <Page title="Opportunity radar" lead="Median demand divided by bookable supply. Above 1.00, demand outruns supply.">
      <div className="toggle" role="group" aria-label="Product">
        {(["hotel", "air"] as const).map((p) => (
          <button key={p} aria-pressed={product === p} onClick={() => setProduct(p)}>{p === "hotel" ? "Hotels" : "Air"}</button>
        ))}
      </div>
      <Load data={data} error={error} retry={reload}>
        {(map) => {
          const weeks = [...new Set(map.cells.map((c) => c.week_start))].sort();
          const places = [...new Set(map.cells.map((c) => c.destination))];
          return (
            <section>
              <div className="scroll">
                <table className="heat">
                  <thead><tr><th>Destination</th>{weeks.map((w) => (
                    <th key={w}>{new Date(`${w}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</th>
                  ))}</tr></thead>
                  <tbody>{places.map((place) => (
                    <tr key={place}><th scope="row">{place}</th>{weeks.map((week) => {
                      const cell = map.cells.find((c) => c.destination === place && c.week_start === week);
                      return <td key={week} style={cell && { background: shade(cell.pressure) }}>{cell?.pressure.toFixed(2)}</td>;
                    })}</tr>
                  ))}</tbody>
                </table>
              </div>
              <ul className="legend">
                <li><i style={{ background: shade(0.7) }} /> Supply exceeds demand</li>
                <li><i style={{ background: shade(1) }} /> Balanced</li>
                <li><i style={{ background: shade(1.3) }} /> Demand exceeds supply</li>
              </ul>
            </section>
          );
        }}
      </Load>
    </Page>
  );
}
