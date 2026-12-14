import { useState } from "react";
import { Link } from "react-router-dom";
import { type Ledger, useApi } from "../api";
import { Icon } from "../components/brand";
import { StackBar } from "../components/charts";
import { Empty, Figures, Load, matches, Page, SearchFilter, Section, Segments } from "../components/ui";

const verbs = { approve: "Approved", override: "Overridden", reject: "Rejected" };

export function LedgerPage() {
  const { data, error, reload } = useApi<Ledger>("/decisions");
  const [action, setAction] = useState<"all" | keyof typeof verbs>("all");
  const [query, setQuery] = useState("");
  return (
    <Page title="Decision ledger" lead="Every approval, override and rejection, chained so that edits are detected"
      actions={<button className="button" onClick={reload}><Icon name="refresh" size={15} />Verify chain</button>}>
      <Load data={data} error={error} retry={reload}>
        {(ledger) => {
          const shown = [...ledger.records].reverse()
            .filter((r) => (action === "all" || r.action === action) && matches(query, r.position_id, r.actor, r.reason));
          return (
          <>
            <Figures items={[
              { label: "Integrity", value: ledger.intact ? "Intact" : "Broken", tone: ledger.intact ? "good" : "risk",
                note: ledger.intact ? "Chain check passed." : "Chain check failed: a record was changed or removed." },
              { label: "Decisions recorded", value: String(ledger.records.length) },
              { label: "Overrides and rejections", value: String(ledger.records.filter((r) => r.action !== "approve").length) },
            ]} />
            {ledger.records.length > 0 && <Section title="Decision mix"><StackBar parts={[
              { key: "approve", label: "Approved", value: ledger.records.filter((r) => r.action === "approve").length, color: "var(--series-3)" },
              { key: "override", label: "Overridden", value: ledger.records.filter((r) => r.action === "override").length, color: "var(--series-4)" },
              { key: "reject", label: "Rejected", value: ledger.records.filter((r) => r.action === "reject").length, color: "var(--series-2)" },
            ]} /></Section>}
            <Section flush title="Records" note="Newest first"
              aside={ledger.records.length > 0 && <div className="toolbar">
                <SearchFilter value={query} onChange={setQuery} placeholder="Position, person or reason" />
                <Segments<"all" | keyof typeof verbs> label="Decision" value={action} onChange={setAction}
                  options={[["all", "All"], ["approve", "Approved"], ["override", "Overridden"], ["reject", "Rejected"]]} />
              </div>}>
              {ledger.records.length === 0 ? <Empty icon="ledger">No decisions yet. Open a position to record one.</Empty> : shown.length === 0 ? <Empty icon="search">No records match.</Empty> : (
                <div className="scroll"><table>
                  <thead><tr><th className="num">Entry</th><th>When</th><th>Position</th><th>Decision</th><th>By</th><th>Reason</th><th>Record hash</th></tr></thead>
                  <tbody>{shown.map((r) => (
                    <tr key={r.sequence}><td className="num">{r.sequence}</td>
                      <td>{new Date(r.recorded_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}</td>
                      <td><Link to={`/positions/${r.position_id}`}>{r.position_id}</Link></td>
                      <td><span className={`action ${r.action}`}><Icon name={r.action === "approve" ? "check" : r.action === "reject" ? "x" : "alert"} size={14} />{verbs[r.action]}</span>{r.units != null && <small>{r.units} units</small>}</td>
                      <td>{r.actor}</td><td className="reason">{r.reason}</td>
                      <td><code title={r.record_hash}>{r.record_hash.slice(0, 12)}</code></td></tr>
                  ))}</tbody>
                </table></div>
              )}
            </Section>
          </>
          );
        }}
      </Load>
    </Page>
  );
}
