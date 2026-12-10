import { type Explanation, type ReleaseAdvice, type Sensitivity, useApi } from "../api";
import { day, rupees } from "../format";
import { Load, Notice, Section, SourceTag, Waiting } from "./ui";

const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);
const signed = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${rupees(Math.abs(value))}`;

export function ReleaseAdviceCard({ id }: { id: string }) {
  const { data, error, reload } = useApi<ReleaseAdvice>(`/positions/${id}/release-advice`);
  const current = data?.position_id === id ? data : undefined;
  return (
    <Section title="Release advice" note="From bookings to date" aside={current && <SourceTag source={current.source} />}>
      <Load data={current} error={error} retry={reload}>
        {(a) => a.error ? <p className="muted">No advice: {a.error}.</p> : (
          <>
            {a.note && <Notice tone="warn">{a.note}</Notice>}
            <p><span className={`pill ${a.action}`}>{a.action === "release" ? `Release ${a.release_units} units` : "Hold"}</span></p>
            <p>{a.reason}</p>
            <table className="plain"><tbody>
              <tr><td>Booked to date</td><td className="num">{a.booked_to_date}</td></tr>
              {a.expected_to_date && <tr><td>Expected by now (10–90%)</td><td className="num">{a.expected_to_date.p10} – {a.expected_to_date.p90}</td></tr>}
              <tr><td>Units held → recommended</td><td className="num">{a.current_units} → {a.recommended_units}</td></tr>
              <tr><td>Expected profit change</td><td className="num">{signed(a.expected_profit_change ?? 0)}</td></tr>
              <tr><td>Chance of a loss: hold → recommended</td><td className="num">{percent(a.prob_loss_hold)} → {percent(a.prob_loss_recommended)}</td></tr>
              <tr><td>Release by</td><td className="num">{a.release_by ? day(a.release_by) : "No release"}</td></tr>
            </tbody></table>
          </>
        )}
      </Load>
    </Section>
  );
}

export function ForecastDrivers({ id }: { id: string }) {
  const { data, error, reload } = useApi<Explanation>(`/positions/${id}/explanation`);
  const current = data?.position_id === id ? data : undefined;
  return (
    <Section title="Why this forecast" note="What moves demand for this week against an average week" aside={current && <SourceTag source={current.source} />}>
      {!current && !error && <Waiting text="Breaking down the forecast. The first one takes about 12 seconds…" />}
      {(current || error) && <Load data={current} error={error} retry={reload}>
        {(e) => e.error ? <p className="muted">No breakdown: {e.error}.</p> : (
          <>
            <table className="plain">
              <thead><tr><th>Driver</th><th className="num">Effect ({e.unit})</th><th className="num">Against average</th></tr></thead>
              <tbody>
                <tr><td>Average week</td><td className="num">{Math.round(e.average_week ?? 0)}</td><td /></tr>
                {e.drivers.map((d) => (
                  <tr key={d.driver}><td>{d.label}</td>
                    <td className={`num ${d.direction === "up" ? "up" : d.direction === "down" ? "down" : ""}`}>{d.effect > 0 ? "+" : ""}{Math.round(d.effect)}</td>
                    <td className="num">{percent(d.effect_share_of_average)}</td></tr>
                ))}
                <tr><td><b>Forecast for the market series</b></td><td className="num"><b>{Math.round(e.series_forecast_p50 ?? 0)}</b></td><td /></tr>
              </tbody>
            </table>
            <p className="muted">This lot's share of it: {Math.round(e.lot_demand_p50 ?? 0)} (median).</p>
          </>
        )}
      </Load>}
    </Section>
  );
}

/** Held positions (or one lot) re-scored with one input moved at a time. */
export function SensitivityCard({ id }: { id?: string }) {
  const { data, error, reload } = useApi<Sensitivity>(id ? `/sensitivity?position_id=${id}` : "/sensitivity");
  const current = data && (data.position_id ?? undefined) === id ? data : undefined;
  return (
    <Section flush title="Sensitivity" note="One input moved at a time. Positions are re-scored, not re-planned." aside={current && <SourceTag source={current.source} />}>
      <Load data={current} error={error} retry={reload}>
        {(s) => s.error ? <p className="muted pad">Not available: {s.error}.</p> : (
          <div className="scroll"><table>
            <thead><tr><th>Change</th><th className="num">Expected profit</th><th className="num">Against today</th><th className="num">Chance of loss</th><th className="num">Worst 5%</th></tr></thead>
            <tbody>{s.rows.map((r) => (
              <tr key={r.label}><td>{r.label}</td><td className="num">{rupees(r.expected_profit)}</td>
                <td className="num">{r.change_vs_baseline ? `${r.change_vs_baseline > 0 ? "+" : ""}${(r.change_vs_baseline * 100).toFixed(1)}%` : "–"}</td>
                <td className="num">{percent(r.prob_loss)}</td><td className="num">{rupees(r.cvar95_loss)}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Load>
    </Section>
  );
}
