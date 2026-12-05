import { type FormEvent, useState } from "react";
import { useParams } from "react-router-dom";
import { type DecisionAction, type PositionDetail, request, useApi } from "../api";
import { PaceChart } from "../components/PaceChart";
import { Figures, Load, Page, Terms } from "../components/ui";
import { day, rupees } from "../format";

function Decide({ id, abstain }: { id: string; abstain: boolean }) {
  const [action, setAction] = useState<DecisionAction>(abstain ? "reject" : "approve");
  const [actor, setActor] = useState("");
  const [reason, setReason] = useState("");
  const [units, setUnits] = useState("");
  const [status, setStatus] = useState<{ ok: boolean; text: string }>();
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const record = await request<{ sequence: number }>(`/positions/${id}/decisions`, {
        action, actor, reason, units: action === "override" ? Number(units) : null,
      });
      setStatus({ ok: true, text: `Recorded as ledger entry ${record.sequence}.` });
      setReason("");
    } catch (failure) {
      setStatus({ ok: false, text: (failure as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="decide">
      <label>Decision
        <select value={action} onChange={(e) => setAction(e.target.value as DecisionAction)}>
          {!abstain && <option value="approve">Approve</option>}<option value="override">Override units</option><option value="reject">Reject</option>
        </select>
      </label>
      {action === "override" && (
        <label>Units<input type="number" min={0} required value={units} onChange={(e) => setUnits(e.target.value)} /></label>
      )}
      <label>Your name<input required minLength={2} value={actor} onChange={(e) => setActor(e.target.value)} /></label>
      <label className="wide">Reason<input required minLength={5} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <button className="primary" disabled={busy}>{busy ? "Recording…" : "Record decision"}</button>
      {status && <p role="status" className={status.ok ? "" : "bad"}>{status.text}</p>}
    </form>
  );
}

export function PositionPage() {
  const { id = "" } = useParams();
  const { data, error, reload } = useApi<PositionDetail>(`/positions/${id}`);
  const current = data?.position.id === id ? data : undefined;
  return (
    <Page title={current?.position.name ?? "Position"}
      lead={current && `${current.position.destination}, travel ${day(current.position.travel_start)} to ${day(current.position.travel_end)}`}>
      <Load data={current} error={error} retry={reload}>
        {({ position: p, pace }) => (
          <>
            <p className="verdict"><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} />
              {p.release_by && <span>Release by {day(p.release_by)}</span>}</p>
            {p.verdict === "abstain" ? (
              <div className="notice">No recommendation. Missing: {p.missing_data?.join(", ")}.</div>
            ) : (
              <>
                <Figures items={[
                  { label: "Units", value: String(p.units), note: `Median demand ${p.demand.p50}` },
                  { label: "Buy rate", value: rupees(p.unit_cost), note: `Sell rate ${rupees(p.sell_price)}` },
                  { label: "Capital", value: rupees(p.capital) },
                  { label: "Profit above free sale", value: rupees(p.incremental_profit) },
                  { label: "Loss in worst 5%", value: rupees(p.downside) },
                ]} />
                <section><h2>Booking pace</h2><PaceChart pace={pace} units={p.units} /></section>
              </>
            )}
            <section><h2>Why</h2><ul className="reasons">{p.reasons.map((r) => <li key={r}>{r}</li>)}</ul></section>
            <section><h2>Record a decision</h2><Decide key={p.id} id={p.id} abstain={p.verdict === "abstain"} /></section>
          </>
        )}
      </Load>
    </Page>
  );
}
