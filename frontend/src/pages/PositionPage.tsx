import { type FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { type DecisionAction, type PositionDetail, request, type TrackRecord, useApi } from "../api";
import { PaceChart } from "../components/PaceChart";
import { ForecastDrivers, ReleaseAdviceCard, SensitivityCard } from "../components/insights";
import { Icon } from "../components/brand";
import { Figures, Load, Notice, Page, Section, Segments, SourceTag, Tabs, Terms } from "../components/ui";
import { day, rupees, share } from "../format";
import { useUser } from "../session";

function Decide({ id, abstain }: { id: string; abstain: boolean }) {
  const [action, setAction] = useState<DecisionAction>(abstain ? "reject" : "approve");
  const [reason, setReason] = useState("");
  const [units, setUnits] = useState("");
  const [status, setStatus] = useState<{ ok: boolean; text: string }>();
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const record = await request<{ sequence: number }>(`/positions/${id}/decisions`, {
        action, reason, units: action === "override" ? Number(units) : null,
      });
      setStatus({ ok: true, text: `Recorded as ledger entry ${record.sequence}.` });
      setReason("");
    } catch (failure) {
      setStatus({ ok: false, text: (failure as Error).message });
    } finally {
      setBusy(false);
    }
  }

  const options: [DecisionAction, string][] = [["approve", "Approve"], ["override", "Override"], ["reject", "Reject"]];
  return (
    <form onSubmit={submit} className="form">
      <Segments label="Decision" value={action} onChange={setAction} options={abstain ? options.slice(1) : options} />
      {action === "override" && (
        <label>Units<input type="number" min={0} required value={units} onChange={(e) => setUnits(e.target.value)} /></label>
      )}
      <label>Reason<textarea required minLength={5} maxLength={500} rows={3} value={reason}
        placeholder="What supports this decision?" onChange={(e) => setReason(e.target.value)} /></label>
      <button className="button primary" disabled={busy}>{busy ? "Recording…" : <><Icon name="check" size={15} />Record decision</>}</button>
      {status && <Notice tone={status.ok ? "good" : "bad"} role="status">{status.text}</Notice>}
    </form>
  );
}

/** Warns when forecasts for this destination have missed their accuracy target. */
function Gate({ destination }: { destination: string }) {
  const { data } = useApi<TrackRecord>("/track-record");
  const record = data?.forecasts?.by_destination.find((d) => d.destination === destination);
  if (!record || record.on_target) return null;
  return (
    <Notice tone="warn"><b>Check this one yourself.</b> Forecasts for {destination} have been outside their accuracy target
      (the 10–90% range held {Math.round(record.coverage_p10_p90 * 100)}% of the time). <Link to="/models">Track record</Link></Notice>
  );
}

function DemandRange({ p }: { p: PositionDetail["position"] }) {
  const top = Math.max(p.demand.p90, p.units, 1) * 1.08;
  const at = (v: number) => `${(v / top) * 100}%`;
  return (
    <>
      <div className="rangebar" role="img" aria-label={`Demand ${p.demand.p10} to ${p.demand.p90}, median ${p.demand.p50}; ${p.units} units committed`}>
        <span className="track" />
        <span className="range" style={{ left: at(p.demand.p10), width: `${((p.demand.p90 - p.demand.p10) / top) * 100}%` }} />
        <span className="tick" style={{ left: at(p.demand.p50), background: "var(--series-1)" }}><span>Median {p.demand.p50}</span></span>
        {p.units > 0 && <span className="tick" style={{ left: at(p.units), background: "var(--series-2)", top: 10, height: 14 }} />}
      </div>
      <table className="plain"><tbody>
        <tr><td>Low (10th percentile)</td><td className="num">{p.demand.p10}</td></tr>
        <tr><td>Median</td><td className="num">{p.demand.p50}</td></tr>
        <tr><td>High (90th percentile)</td><td className="num">{p.demand.p90}</td></tr>
        {p.units > 0 && <tr><td><span className="terms"><i style={{ background: "var(--series-2)" }} />Units committed</span></td><td className="num">{p.units}</td></tr>}
      </tbody></table>
    </>
  );
}

export function PositionPage() {
  const user = useUser();
  const { id = "" } = useParams();
  const { data, error, reload } = useApi<PositionDetail>(`/positions/${id}`);
  const current = data?.position.id === id ? data : undefined;
  const p = current?.position;
  return (
    <Page title={p?.name ?? "Position"} crumbs={<><Link to="/">Dashboard</Link> / {id}</>}
      lead={p && `${p.destination} · ${day(p.travel_start)} to ${day(p.travel_end)}`}
      actions={p && <div className="verdict"><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} />
        {p.release_by && <small>Release by {day(p.release_by)}</small>}</div>}>
      <Load data={current} error={error} retry={reload}>
        {({ position: p, pace }) => (
          <>
            {current!.source === "synthetic" && <Gate destination={p.destination} />}
            {p.verdict === "abstain" ? (
              <Notice tone="warn"><b>No recommendation.</b> Missing: {p.missing_data?.join(", ")}.</Notice>
            ) : (
              <Figures items={[
                { label: "Units", value: String(p.units), note: `Median demand ${p.demand.p50}` },
                { label: "Buy rate", value: rupees(p.unit_cost), note: `Sell ${rupees(p.sell_price)} · margin ${share(p.sell_price - p.unit_cost, p.sell_price)}` },
                { label: "Capital", value: rupees(p.capital), note: "Due at commitment" },
                { label: "Profit above free sale", value: rupees(p.incremental_profit), tone: "good" },
                { label: "Loss in worst 5%", value: rupees(p.downside), tone: "risk" },
              ]} />
            )}
            <div className="grid-3-1">
              <div>
                <Tabs key={p.id} label="Evidence for this position" tabs={[
                  { key: "summary", label: "Summary", content: <>
                    {p.verdict !== "abstain" && <Section title="Booking pace" note="Booked up to today, then the forecast range" aside={<SourceTag source={current!.source} />}><PaceChart pace={pace} units={p.units} /></Section>}
                    <Section title="Why this view"><ul className="reasons">{p.reasons.map((r) => <li key={r}>{r}</li>)}</ul></Section>
                  </> },
                  ...(current!.source !== "sample" ? [{ key: "drivers", label: "Forecast drivers", content: <ForecastDrivers id={p.id} /> }] : []),
                  ...(current!.source !== "sample" && p.instrument !== "free_sale" && p.verdict !== "abstain" ? [{ key: "sensitivity", label: "Sensitivity", content: <SensitivityCard id={p.id} /> }] : []),
                ]} />
              </div>
              <div>
                <Section title="Your decision" note="Saved to the ledger under your name">
                  {user.role === "approver"
                    ? <Decide key={p.id} id={p.id} abstain={p.verdict === "abstain"} />
                    : <p className="muted">Only an approver can record decisions.</p>}
                </Section>
                {current!.source !== "sample" && p.instrument !== "free_sale" && p.verdict !== "abstain" && <ReleaseAdviceCard id={p.id} />}
                {p.instrument !== "free_sale" && p.verdict !== "abstain" && (
                  <Section flush title="Desks for this position">
                    <div className="shortcuts">
                      <Link className="shortcut" to={`/supplier/${p.id}`}><span><b>Contract terms and brief</b><small>Value each set of terms</small></span><Icon name="chevron" /></Link>
                      <Link className="shortcut" to={`/pricing/${p.id}`}><span><b>Price grid</b><small>Profit at each selling price</small></span><Icon name="chevron" /></Link>
                    </div>
                  </Section>
                )}
                <Section title="Demand range" note="Expected units sold, against what is committed"><DemandRange p={p} /></Section>
              </div>
            </div>
          </>
        )}
      </Load>
    </Page>
  );
}
