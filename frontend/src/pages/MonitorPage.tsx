import { useState } from "react";
import { Link } from "react-router-dom";
import { type Monitor, useApi } from "../api";
import { Inbox } from "../components/Inbox";
import { Bullet, StackBar } from "../components/charts";
import { CsvButton, Empty, Figures, Load, Notice, Page, Section, Segments, SourceTag, Terms, Waiting } from "../components/ui";
import { day, downloadCsv, share } from "../format";

type Row = Monitor["positions"][number];
type Filter = "all" | "due" | Row["status"];

const statusText: Record<Row["status"], string> = { behind: "Behind", on_track: "On track", ahead: "Ahead" };
const statusColor: Record<Row["status"], string> = { behind: "var(--series-2)", on_track: "var(--series-3)", ahead: "var(--series-1)" };

export function MonitorPage() {
  const { data, error, reload } = useApi<Monitor>("/monitor");
  const [filter, setFilter] = useState<Filter>("all");
  return (
    <Page title="Position monitor" eyebrow="Watch"
      lead="Bookings to date on every held position against the range expected by now, and the release decisions coming up.">
      {!data && !error && <Waiting text="Checking every position against its expected pace…" />}
      <Load data={data} error={error} retry={reload}>
        {(m) => {
          const rows = m.positions
            .filter((r) => filter === "all" || (filter === "due" ? r.release_decision_due : r.status === filter))
            .sort((a, b) => Number(b.release_decision_due) - Number(a.release_decision_due) || (a.days_to_release ?? 1e9) - (b.days_to_release ?? 1e9));
          return (
            <>
              <Figures items={[
                { label: "Behind pace", value: String(m.counts.behind), icon: "alert", note: "Below the 10th percentile expected by now", tone: m.counts.behind ? "risk" : undefined },
                { label: "On track", value: String(m.counts.on_track), icon: "check", tone: "good", note: "Inside the expected range" },
                { label: "Ahead of pace", value: String(m.counts.ahead), icon: "trend", tone: "accent", note: "Above the 90th percentile" },
                { label: "Release decisions due", value: String(m.release_decisions_due), icon: "clock", note: "Within the next 14 days", tone: m.release_decisions_due ? "risk" : undefined },
              ]} />
              <div className="grid-3-1">
                <div><Section title="Action inbox" note="Release decisions due within 14 days first, then positions off pace"><Inbox monitor={m} limit={6} /></Section></div>
                <div><Section title="Pace across held positions" note="Bookings to date against the range expected by now">
                  <StackBar parts={[
                    { key: "behind", label: "Behind", value: m.counts.behind, color: statusColor.behind },
                    { key: "on_track", label: "On track", value: m.counts.on_track, color: statusColor.on_track },
                    { key: "ahead", label: "Ahead", value: m.counts.ahead, color: statusColor.ahead },
                  ]} />
                  <p className="muted" style={{ marginTop: 16 }}>In the table below, the shaded band is the 10–90% range expected by now, the line is the median, and the dot is what has booked.</p>
                </Section></div>
              </div>
              {m.note && <Notice tone="warn">{m.note}</Notice>}
              <Section flush title="Held positions" note={`As of ${day(m.as_of)}. Release decisions due first.`}
                aside={<div className="toolbar"><SourceTag source={m.source} />
                  <CsvButton onClick={() => downloadCsv("position-monitor", ["id", "destination", "week_start", "terms", "units", "booked_to_date", "expected_p10", "expected_p50", "expected_p90", "status", "release_by", "days_to_release", "release_decision_due"],
                    rows.map((r) => [r.id, r.destination, r.week_start, r.instrument, r.units, r.booked_to_date, r.expected_to_date.p10, r.expected_to_date.p50, r.expected_to_date.p90, r.status, r.release_by, r.days_to_release, r.release_decision_due]))} />
                  <Segments<Filter> label="Show" value={filter} onChange={setFilter}
                    options={[["all", "All"], ["due", "Release due"], ["behind", "Behind"], ["on_track", "On track"], ["ahead", "Ahead"]]} /></div>}>
                {rows.length === 0 ? <Empty icon="search">No positions match.</Empty> : (
                  <div className="scroll"><table>
                    <thead><tr><th>Position</th><th>Terms</th><th className="num">Units</th><th className="num">Booked</th>
                      <th>Booked against expected</th><th className="num">Expected (10–90%)</th><th>Status</th><th>Release by</th></tr></thead>
                    <tbody>{rows.map((r) => (
                      <tr key={r.id}>
                        <td><Link to={`/positions/${r.id}`}>{r.destination}</Link><small>Week of {day(r.week_start)}</small></td>
                        <td><Terms instrument={r.instrument} /></td>
                        <td className="num">{r.units}</td>
                        <td className="num">{r.booked_to_date}<small>{share(r.booked_to_date, r.units)} of units</small></td>
                        <td><Bullet units={r.units} low={r.expected_to_date.p10} mid={r.expected_to_date.p50} high={r.expected_to_date.p90} booked={r.booked_to_date} color={statusColor[r.status]} /></td>
                        <td className="num">{r.expected_to_date.p10} – {r.expected_to_date.p90}<small>median {r.expected_to_date.p50}</small></td>
                        <td><span className={`pill ${r.status}`}>{statusText[r.status]}</span></td>
                        <td>{r.release_by ? <>{day(r.release_by)}<small>{r.days_to_release != null && r.days_to_release >= 0 ? `in ${r.days_to_release} days` : "passed"}</small></> : <span className="muted">No release</span>}
                          {r.release_decision_due && <span className="pill due">Decide now</span>}</td>
                      </tr>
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
