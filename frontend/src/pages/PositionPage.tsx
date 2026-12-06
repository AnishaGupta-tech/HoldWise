import { type FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { type DecisionAction, type PositionDetail, request, useApi } from "../api";
import { PaceChart } from "../components/PaceChart";
import { Figures, Load, Page, Section, Segments, Terms } from "../components/ui";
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
      <button className="button primary" disabled={busy}>{busy ? "Recording…" : "Record decision"}</button>
      {status && <p role="status" className={status.ok ? "good-text" : "bad"}>{status.text}</p>}
    </form>
  );
}

export function PositionPage() {
  const user = useUser();
  const { id = "" } = useParams();
  const { data, error, reload } = useApi<PositionDetail>(`/positions/${id}`);
  const current = data?.position.id === id ? data : undefined;
  const p = current?.position;
  return (
    <Page title={p?.name ?? "Position"} eyebrow={<><Link to="/">Portfolio</Link> / {id}</>}
      lead={p && `${p.destination} · ${day(p.travel_start)} to ${day(p.travel_end)}`}
      actions={p && <div className="verdict"><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} />
        {p.release_by && <small>Release by {day(p.release_by)}</small>}</div>}>
      <Load data={current} error={error} retry={reload}>
        {({ position: p, pace }) => (
          <>
            {p.verdict === "abstain" ? (
              <div className="notice"><b>No recommendation.</b> Missing: {p.missing_data?.join(", ")}.</div>
            ) : (
              <Figures items={[
                { label: "Units", value: String(p.units), note: `Median demand ${p.demand.p50}` },
                { label: "Buy rate", value: rupees(p.unit_cost), note: `Sell ${rupees(p.sell_price)} · margin ${share(p.sell_price - p.unit_cost, p.sell_price)}` },
                { label: "Capital", value: rupees(p.capital), note: "Due at commitment" },
                { label: "Profit above free sale", value: rupees(p.incremental_profit), tone: "good" },
                { label: "Loss in worst 5%", value: rupees(p.downside), tone: "risk" },
              ]} />
            )}
            <div className="columns wide-left">
              <div>
                {p.verdict !== "abstain" && <Section title="Booking pace" note="Bookings so far and the forecast range"><PaceChart pace={pace} units={p.units} /></Section>}
                <Section title="Why this view"><ul className="reasons">{p.reasons.map((r) => <li key={r}>{r}</li>)}</ul></Section>
              </div>
              <div>
                <Section title="Your decision" note="Saved to the ledger under your name">
                  {user.role === "approver"
                    ? <Decide key={p.id} id={p.id} abstain={p.verdict === "abstain"} />
                    : <p className="muted">Only an approver can record decisions.</p>}
                </Section>
                <Section title="Demand range">
                  <table className="plain"><tbody>
                    <tr><td>Low (10th percentile)</td><td className="num">{p.demand.p10}</td></tr>
                    <tr><td>Median</td><td className="num">{p.demand.p50}</td></tr>
                    <tr><td>High (90th percentile)</td><td className="num">{p.demand.p90}</td></tr>
                  </tbody></table>
                </Section>
              </div>
            </div>
          </>
        )}
      </Load>
    </Page>
  );
}
