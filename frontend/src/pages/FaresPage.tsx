import { useState } from "react";
import { type FareOutlook, useApi } from "../api";
import { Load, Notice, Page, Section, SourceTag, Waiting } from "../components/ui";
import { day, INR_PER_USD, rupees } from "../format";

const fare = (usd: number) => rupees(usd * INR_PER_USD);

export function FaresPage() {
  const [route, setRoute] = useState("DFW-ORD");
  const [routes, setRoutes] = useState<string[]>([]);
  const { data, error, reload } = useApi<FareOutlook>(`/fares/${route}`);
  // An unknown route answers with the list of routes; ask once to fill the picker.
  const list = useApi<FareOutlook>(data && !routes.length ? "/fares/list" : null);
  if (list.data?.routes.length && !routes.length) setRoutes(list.data.routes);
  const current = data?.route === route ? data : undefined;
  return (
    <Page title="Air fare outlook" eyebrow={<>Decide <SourceTag source="real data" /></>}
      lead="The market fare seven days ahead for each departure, to help decide whether to lock series seats now or wait.">
      <Notice tone="warn">REAL DATA, public, research and education use only, not TBO. US routes. Fares are converted from US dollars at an assumed ₹{INR_PER_USD} per dollar.</Notice>
      <label className="picker">Route
        <select value={route} onChange={(e) => setRoute(e.target.value)}>
          {(routes.length ? routes : [route]).map((r) => <option key={r}>{r}</option>)}
        </select>
      </label>
      {!current && !error && <Waiting text="Reading fares. The first route takes about 20 seconds…" />}
      {(current || error) && <Load data={current} error={error} retry={reload}>
        {(f) => (
          <>
            <Notice><b>{f.hint}</b> As of {f.as_of && day(f.as_of)}, looking {f.horizon_days} days ahead.</Notice>
            <Section flush title={`Departures on ${f.route}`} note={f.model}>
              <div className="scroll"><table>
                <thead><tr><th>Departure</th><th className="num">Fare today</th><th className="num">In 7 days (median)</th><th className="num">10–90%</th><th>Hint</th></tr></thead>
                <tbody>{f.departures.map((d) => (
                  <tr key={d.departure_date}><td>{day(d.departure_date)}<small>{d.days_before} days away</small></td>
                    <td className="num">{fare(d.fare)}</td>
                    <td className="num">{fare(d.p50)}<small>{d.change_p50 > 0 ? "+" : ""}{(d.change_p50 * 100).toFixed(1)}%</small></td>
                    <td className="num">{fare(d.p10)} – {fare(d.p90)}</td>
                    <td>{d.hint}</td></tr>
                ))}</tbody>
              </table></div>
            </Section>
          </>
        )}
      </Load>}
    </Page>
  );
}
