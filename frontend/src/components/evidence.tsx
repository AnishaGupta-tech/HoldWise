import { type Pledges, type TrackRecord, useApi } from "../api";
import { day, INR_PER_EUR, rupees } from "../format";
import { BarList } from "./charts";
import { Figures, Load, Section, SourceTag } from "./ui";

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
const share = [
  { key: "planned", label: "Planned", color: "var(--series-neutral)" },
  { key: "earned", label: "Earned", color: "var(--series-1)" },
];

export function TrackRecordCard() {
  const { data, error, reload } = useApi<TrackRecord>("/track-record");
  return (
    <Load data={data} error={error} retry={reload}>
      {(t) => !t.forecasts || !t.profits ? <p className="muted">No track record: {t.error}.</p> : (
        <>
          <Figures items={[
            { label: "Actual fell in the forecast range", value: percent(t.forecasts.overall.coverage_p10_p90), note: "A well-set range holds about 80%" },
            { label: "Forecast lean", value: percent(t.forecasts.overall.bias), note: t.forecasts.overall.bias > 0 ? "Forecasts run high on average" : "Forecasts run low on average" },
            { label: "Earned for every ₹1 planned: modelled", value: `₹${t.profits.synthetic.actual_over_planned.toFixed(2)}`, note: "On the modelled market" },
            { label: "Earned for every ₹1 planned: real hotels", value: `₹${t.profits.real_hotels.realised_over_planned.toFixed(2)}`, note: `${t.profits.real_hotels.plans_with_realised_below_planned} of ${t.profits.real_hotels.plans.length} plans fell short` },
          ]} />
          <Section flush title="Forecasts by destination" note="Where the forecast can be trusted on its own, and where a person should check." aside={<SourceTag source="synthetic" />}>
            <div className="scroll"><table className="roomy">
              <thead><tr><th>Destination</th><th>Actual fell in range</th><th>Lean</th><th>Lot nights</th><th>Verdict</th></tr></thead>
              <tbody>{t.forecasts.by_destination.map((d) => (
                <tr key={d.destination}><td><b>{d.destination}</b></td>
                  <td><span className="gauge" aria-hidden="true"><i className={d.on_target ? "" : "off"} style={{ width: `${d.coverage_p10_p90 * 100}%` }} /></span>{percent(d.coverage_p10_p90)}</td>
                  <td>{percent(d.bias)}</td><td>{d.lot_nights.toLocaleString("en-IN")}</td>
                  <td><span className={`pill ${d.on_target ? "on_track" : "behind"}`}>{d.on_target ? "On target" : "Needs a person"}</span></td></tr>
              ))}</tbody>
            </table></div>
          </Section>
          <div className="grid-2">
            <Section title="Planned against earned: modelled market" aside={<SourceTag source="synthetic" />}>
              <BarList format={rupees} series={share} rows={t.profits.synthetic.plans.map((p) => ({
                key: `${p.world}-${p.origin}`, label: day(p.origin), sub: `Market ${p.world}`,
                values: { planned: p.planned_expected_profit, earned: p.actual_path_profit } }))} />
            </Section>
            <Section title="Planned against earned: real hotels" note={`Portugal hotel bookings; contract terms assumed; converted at ₹${INR_PER_EUR} per euro.`} aside={<SourceTag source="real data" />}>
              <BarList format={rupees} series={share} rows={t.profits.real_hotels.plans.map((p) => ({
                key: p.origin, label: day(p.origin), sub: p.hotels.join(", "),
                values: { planned: p.planned_expected_profit * INR_PER_EUR, earned: p.realised_profit * INR_PER_EUR } }))} />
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
    <Load data={data} error={error} retry={reload}>
      {(p) => p.error ? <p className="muted">{p.error}</p> : (
        <>
          <section className="answer">
            <div>
              <small>Idea tested: agent demand pledges</small>
              <h2>{p.results.some((r) => r.significant) ? "Helps in some cases" : "Not adopted"}</h2>
              <p>Would early, non-binding pledges from travel agents make the demand forecast sharper? {p.results.some((r) => r.significant) ? "See where the gain holds below." : "The gain was too small to tell from chance, so the planner does not use them."}</p>
            </div>
            <SourceTag source="synthetic" />
          </section>
          <div className="steps">
            {p.results.map((r) => (
              <article key={r.scope}>
                <h3>{r.scope}</h3>
                <p>Forecast error, lower is better</p>
                <dl className="pair">
                  <div><dt>Without pledges</dt><dd>{r.pinball_without.toFixed(3)}</dd></div>
                  <div><dt>With pledges</dt><dd>{r.pinball_with.toFixed(3)}</dd></div>
                </dl>
                <p>Change {percent(r.change)} · <b>{r.significant ? "A real difference" : "Could be chance"}</b></p>
              </article>
            ))}
          </div>
        </>
      )}
    </Load>
  );
}
