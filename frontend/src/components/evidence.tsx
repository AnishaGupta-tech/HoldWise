import { type Pledges, type TrackRecord, useApi } from "../api";
import { day, INR_PER_EUR, rupees } from "../format";
import { Load, Section, SourceTag } from "./ui";

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

export function TrackRecordCard() {
  const { data, error, reload } = useApi<TrackRecord>("/track-record");
  return (
    <Load data={data} error={error} retry={reload}>
      {(t) => !t.forecasts || !t.profits ? <p className="muted">No track record: {t.error}.</p> : (
        <>
          <Section flush title="Track record: forecasts" aside={<SourceTag source="synthetic" />}
            note={`10–90% band held ${percent(t.forecasts.overall.coverage_p10_p90)} of the time, bias ${percent(t.forecasts.overall.bias)}.`}>
            <div className="scroll"><table>
              <thead><tr><th>Destination</th><th className="num">Lot nights</th><th className="num">Band hit rate</th><th className="num">Bias</th><th>Autonomy gate</th></tr></thead>
              <tbody>{t.forecasts.by_destination.map((d) => (
                <tr key={d.destination}><td>{d.destination}</td><td className="num">{d.lot_nights.toLocaleString("en-IN")}</td>
                  <td className="num">{percent(d.coverage_p10_p90)}</td><td className="num">{percent(d.bias)}</td>
                  <td><span className={`pill ${d.on_target ? "on_track" : "behind"}`}>{d.on_target ? "Forecast on target" : "Needs a person"}</span></td></tr>
              ))}</tbody>
            </table></div>
          </Section>
          <div className="grid-2">
            <Section flush title="Planned against earned: modelled market" aside={<SourceTag source="synthetic" />}
              note={`Earned ${t.profits.synthetic.actual_over_planned.toFixed(2)}× planned.`}>
              <div className="scroll"><table>
                <thead><tr><th>Plan</th><th className="num">Planned</th><th className="num">Earned</th></tr></thead>
                <tbody>{t.profits.synthetic.plans.map((p) => (
                  <tr key={`${p.world}-${p.origin}`}><td>World {p.world}<small>{day(p.origin)}</small></td>
                    <td className="num">{rupees(p.planned_expected_profit)}</td><td className="num">{rupees(p.actual_path_profit)}</td></tr>
                ))}</tbody>
              </table></div>
            </Section>
            <Section flush title="Planned against earned: real hotels" aside={<SourceTag source="real data" />}
              note={`Portugal hotel bookings; contract terms assumed; converted at ₹${INR_PER_EUR} per euro. Earned ${t.profits.real_hotels.realised_over_planned.toFixed(2)}× planned; ${t.profits.real_hotels.plans_with_realised_below_planned} of ${t.profits.real_hotels.plans.length} below plan.`}>
              <div className="scroll"><table>
                <thead><tr><th>Plan</th><th className="num">Planned</th><th className="num">Earned</th></tr></thead>
                <tbody>{t.profits.real_hotels.plans.map((p) => (
                  <tr key={p.origin}><td>{day(p.origin)}<small>{p.hotels.join(", ")}</small></td>
                    <td className="num">{rupees(p.planned_expected_profit * INR_PER_EUR)}</td>
                    <td className="num">{rupees(p.realised_profit * INR_PER_EUR)}</td></tr>
                ))}</tbody>
              </table></div>
            </Section>
          </div>
        </>
      )}
    </Load>
  );
}

export function PledgesCard() {
  const { data, error, reload } = useApi<Pledges>("/pledges");
  return (
    <Section flush title="Tested idea: agent demand pledges" aside={<SourceTag source="synthetic" />}
      note="Would soft pledges from agents sharpen the forecast? No significant gain on modelled pledges, so the planner does not use them.">
      <Load data={data} error={error} retry={reload}>
        {(p) => p.error ? <p className="muted pad">{p.error}</p> : (
          <div className="scroll"><table>
            <thead><tr><th>Scope</th><th className="num">Forecast error without</th><th className="num">With</th><th className="num">Change</th><th>Significant</th></tr></thead>
            <tbody>{p.results.map((r) => (
              <tr key={r.scope}><td>{r.scope}</td><td className="num">{r.pinball_without.toFixed(3)}</td><td className="num">{r.pinball_with.toFixed(3)}</td>
                <td className="num">{percent(r.change)}</td><td>{r.significant ? "Yes" : "No"}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Load>
    </Section>
  );
}
