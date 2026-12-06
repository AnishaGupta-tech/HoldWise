import { Link } from "react-router-dom";
import { type Ledger, useApi } from "../api";
import { Figures, Load, Page, Section } from "../components/ui";

const verbs = { approve: "Approved", override: "Overridden", reject: "Rejected" };

export function LedgerPage() {
  const { data, error, reload } = useApi<Ledger>("/decisions");
  return (
    <Page title="Decision ledger" eyebrow="Govern" lead="Every approval, override and rejection, chained so that edits are detected"
      actions={<button className="button" onClick={reload}>Check again</button>}>
      <Load data={data} error={error} retry={reload}>
        {(ledger) => (
          <>
            <Figures items={[
              { label: "Integrity", value: ledger.intact ? "Intact" : "Broken", tone: ledger.intact ? "good" : "risk",
                note: ledger.intact ? "Chain check passed." : "Chain check failed: a record was changed or removed." },
              { label: "Decisions recorded", value: String(ledger.records.length) },
              { label: "Overrides and rejections", value: String(ledger.records.filter((r) => r.action !== "approve").length) },
            ]} />
            <Section flush title="Records" note="Newest first">
              {ledger.records.length === 0 ? <p className="muted pad">No decisions yet. Open a position to record one.</p> : (
                <div className="scroll"><table>
                  <thead><tr><th className="num">Entry</th><th>When</th><th>Position</th><th>Decision</th><th>By</th><th>Reason</th><th>Record hash</th></tr></thead>
                  <tbody>{[...ledger.records].reverse().map((r) => (
                    <tr key={r.sequence}><td className="num">{r.sequence}</td>
                      <td>{new Date(r.recorded_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</td>
                      <td><Link to={`/positions/${r.position_id}`}>{r.position_id}</Link></td>
                      <td><span className={`action ${r.action}`}>{verbs[r.action]}</span>{r.units != null && <small>{r.units} units</small>}</td>
                      <td>{r.actor}</td><td className="reason">{r.reason}</td>
                      <td><code title={r.record_hash}>{r.record_hash.slice(0, 12)}</code></td></tr>
                  ))}</tbody>
                </table></div>
              )}
            </Section>
          </>
        )}
      </Load>
    </Page>
  );
}
