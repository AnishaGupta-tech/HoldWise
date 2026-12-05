import { type Ledger, useApi } from "../api";
import { Load, Page } from "../components/ui";

export function LedgerPage() {
  const { data, error, reload } = useApi<Ledger>("/decisions");
  return (
    <Page title="Decision ledger" lead="Every approval, override and rejection, chained so that edits are detected.">
      <Load data={data} error={error} retry={reload}>
        {(ledger) => (
          <section>
            <p className={ledger.intact ? "muted" : "bad"}>
              {ledger.intact ? "Chain check passed." : "Chain check failed: a record was changed or removed."}
            </p>
            {ledger.records.length === 0 ? <p className="muted">No decisions yet. Record one from a position.</p> : (
              <div className="scroll"><table>
                <thead><tr><th className="num">Entry</th><th>When</th><th>Position</th><th>Decision</th><th>By</th><th>Reason</th><th>Hash</th></tr></thead>
                <tbody>{[...ledger.records].reverse().map((r) => (
                  <tr key={r.sequence}><td className="num">{r.sequence}</td><td>{new Date(r.recorded_at).toLocaleString("en-GB")}</td>
                    <td>{r.position_id}</td><td>{r.action}{r.units != null && `, ${r.units} units`}</td><td>{r.actor}</td><td>{r.reason}</td>
                    <td><code>{r.record_hash.slice(0, 12)}</code></td></tr>
                ))}</tbody>
              </table></div>
            )}
          </section>
        )}
      </Load>
    </Page>
  );
}
