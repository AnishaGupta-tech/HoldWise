import { useState } from "react";
import { Link } from "react-router-dom";
import { type DirectCandidates, type Instrument, type Monitor, type Portfolio, useApi } from "../api";
import { BarList } from "../components/charts";
import { CsvButton, Figures, matches, Load, Page, SearchFilter, Section, Segments, SelectFilter, SourceTag, Tabs, Terms, Waiting } from "../components/ui";
import { day, downloadCsv, instrumentName, rupees, share } from "../format";

type Row = Portfolio["positions"][number] & { watch?: Monitor["positions"][number] };
type Filter = "all" | "releasable" | "locked";
const statusText = { behind: "Behind", on_track: "On track", ahead: "Ahead" } as const;

function Utilisation({ booked, units }: { booked?: number; units: number }) {
  if (booked == null || !units) return <span className="muted">–</span>;
  const used = Math.min(1, booked / units);
  return <><span className="util" aria-hidden="true"><i style={{ width: `${used * 100}%` }} /></span>{share(booked, units)}</>;
}

function Scorecard({ rows }: { rows: Row[] }) {
  const by = new Map<string, { contracts: number; units: number; booked: number; expected: number; capital: number; profit: number; behind: number }>();
  for (const r of rows) {
    const s = by.get(r.destination) ?? { contracts: 0, units: 0, booked: 0, expected: 0, capital: 0, profit: 0, behind: 0 };
    s.contracts += 1; s.units += r.units; s.capital += r.capital; s.profit += r.incremental_profit;
    s.booked += r.watch?.booked_to_date ?? 0; s.expected += r.watch?.expected_to_date.p50 ?? 0;
    s.behind += r.watch?.status === "behind" ? 1 : 0;
    by.set(r.destination, s);
  }
  const list = [...by].sort((a, b) => b[1].capital - a[1].capital);
  return (
    <Section flush title="By destination" note="Pickup to date against the median expected by now. Below 100% means slower than expected.">
      <div className="scroll"><table>
        <thead><tr><th>Destination</th><th className="num">Contracts</th><th className="num">Units</th>
          <th className="num">Booked</th><th className="num">Pickup vs expected</th><th className="num">Behind</th></tr></thead>
        <tbody>{list.map(([place, s]) => (
          <tr key={place}><td>{place}</td><td className="num">{s.contracts}</td><td className="num">{s.units}</td>
            <td className="num">{s.booked}</td>
            <td className={`num ${s.expected && s.booked / s.expected < 0.9 ? "down" : ""}`}>{s.expected ? share(s.booked, s.expected) : "–"}</td>
            <td className="num">{s.behind ? <span className="pill behind">{s.behind}</span> : "–"}</td></tr>
        ))}</tbody>
      </table></div>
    </Section>
  );
}

function DirectContracts() {
  const { data, error, reload } = useApi<DirectCandidates>("/direct-contracts");
  const [all, setAll] = useState(false);
  const [where, setWhere] = useState("");
  return (
    <Section flush title="Where a direct contract would pay" note="Direct-contract terms are planning assumptions, not hotel quotes."
      aside={data && <div className="toolbar"><SourceTag source={data.source} />
        <SelectFilter label="Destination" all="All destinations" value={where} onChange={setWhere} options={data.candidates.map((c) => c.destination)} /></div>}>
      <Load data={data} error={error} retry={reload}>
        {(d) => {
          const found = d.candidates.filter((c) => !where || c.destination === where);
          return d.candidates.length === 0 ? <p className="muted pad">No lot gains from a direct contract. {d.note}</p> : (
          <>
            <p className="muted pad">{d.candidates.length} of {d.lots_checked} lots checked gain. {d.note}</p>
            <div className="scroll"><table>
              <thead><tr><th>Position</th><th>Current terms</th><th className="num">Units a night</th><th className="num">Direct unit cost</th>
                <th className="num">Break-even unit cost</th><th className="num">Gain</th><th className="num">Worst 5%: now → direct</th></tr></thead>
              <tbody>{found.slice(0, all ? undefined : 10).map((c) => (
                <tr key={c.position_id}>
                  <td><Link to={`/supplier/${c.position_id}`}>{c.destination}</Link><small>Week of {day(c.week_start)}</small></td>
                  <td><Terms instrument={c.current_instrument} /></td>
                  <td className="num">{c.direct_qty_per_night}<small>at least {c.min_take_units} units paid</small></td>
                  <td className="num">{rupees(c.direct_unit_cost)}</td>
                  <td className="num">{rupees(c.break_even_unit_cost)}</td>
                  <td className="num up">{rupees(c.gain)}</td>
                  <td className="num">{rupees(c.current_cvar95_loss)} → {rupees(c.direct_cvar95_loss)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {found.length > 10 && <p className="pad"><button type="button" className="button small" onClick={() => setAll(!all)}>{all ? "Show top 10" : `Show all ${found.length}`}</button></p>}
          </>
        );
        }}
      </Load>
    </Section>
  );
}

export function ContractsPage() {
  const portfolio = useApi<Portfolio>("/portfolio");
  const monitor = useApi<Monitor>("/monitor");
  const [filter, setFilter] = useState<Filter>("all");
  const [kind, setKind] = useState<Instrument | "any">("any");
  const [place, setPlace] = useState("");
  const [query, setQuery] = useState("");
  return (
    <Page title="Contracts register"
      lead="Every commitment in one place: the terms, the money at stake, how much has sold and whether units can still be handed back.">
      <Load data={portfolio.data} error={portfolio.error} retry={portfolio.reload}>
        {(p) => {
          const watch = new Map(monitor.data?.positions.map((m) => [m.id, m]));
          const all: Row[] = p.positions.filter((x) => x.instrument !== "free_sale" && x.verdict === "recommend" && x.units > 0)
            .map((x) => ({ ...x, watch: watch.get(x.id) }));
          const releasable = (r: Row) => r.release_by != null && r.release_by > p.as_of;
          const rows = all
            .filter((r) => kind === "any" || r.instrument === kind)
            .filter((r) => (!place || r.destination === place) && matches(query, r.id, r.destination, day(r.travel_start)))
            .filter((r) => filter === "all" || (filter === "releasable") === releasable(r))
            .sort((a, b) => (a.release_by ?? "9999").localeCompare(b.release_by ?? "9999"));
          const kinds = [...new Set(all.map((r) => r.instrument))];
          const units = all.reduce((t, r) => t + r.units, 0);
          const booked = all.reduce((t, r) => t + (r.watch?.booked_to_date ?? 0), 0);
          const locked = all.filter((r) => !releasable(r)).reduce((t, r) => t + r.capital, 0);
          const capital = all.reduce((t, r) => t + r.capital, 0);
          return (
            <>
              <Figures items={[
                { label: "Contracts", value: String(all.length), note: kinds.map((k) => instrumentName[k]).join(", ") },
                { label: "Capital at stake", value: rupees(capital), note: `${share(capital, p.budget)} of budget` },
                { label: "Units sold so far", value: monitor.data ? share(booked, units) : "…", tone: "good", note: `${booked} of ${units} units` },
                { label: "Capital no longer releasable", value: rupees(locked), note: "Release date passed or no release clause", tone: locked ? "risk" : undefined },
              ]} />
              {!monitor.data && !monitor.error && <Waiting text="Loading pickup to date…" />}
              <Tabs label="Contracts" tabs={[
                { key: "register", label: "Commitments", count: all.length, content: <Section flush title="Commitments" note="Earliest release date first"
                aside={<div className="toolbar"><SourceTag source={p.source} />
                  <SearchFilter value={query} onChange={setQuery} placeholder="Search contracts" />
                  <SelectFilter label="Destination" all="All destinations" value={place} onChange={setPlace} options={all.map((r) => r.destination)} />
                  <Segments<Filter> label="Release" value={filter} onChange={setFilter} options={[["all", "All"], ["releasable", "Still releasable"], ["locked", "Locked in"]]} />
                  <Segments<Instrument | "any"> label="Terms" value={kind} onChange={setKind} options={[["any", "Any terms"], ...kinds.map((k) => [k, instrumentName[k]] as [Instrument, string])]} />
                  <CsvButton onClick={() => downloadCsv("contracts", ["id", "destination", "travel_start", "terms", "units", "unit_cost", "capital", "release_by", "booked_to_date", "expected_p10", "expected_p50", "expected_p90", "status", "extra_profit", "downside_cvar95"],
                    rows.map((r) => [r.id, r.destination, r.travel_start, r.instrument, r.units, r.unit_cost, r.capital, r.release_by, r.watch?.booked_to_date, r.watch?.expected_to_date.p10, r.watch?.expected_to_date.p50, r.watch?.expected_to_date.p90, r.watch?.status, r.incremental_profit, r.downside]))} /></div>}>
                <div className="scroll"><table>
                  <thead><tr><th>Position</th><th>Terms</th><th className="num">Units</th><th className="num">Unit cost</th><th className="num">Capital</th>
                    <th>Release by</th><th className="num">Sold</th><th>Pace</th><th /></tr></thead>
                  <tbody>{rows.map((r) => (
                    <tr key={r.id}>
                      <td><Link to={`/positions/${r.id}`}>{r.destination}</Link><small>{day(r.travel_start)} to {day(r.travel_end)}</small></td>
                      <td><Terms instrument={r.instrument} /></td>
                      <td className="num">{r.units}</td>
                      <td className="num">{rupees(r.unit_cost)}</td>
                      <td className="num">{rupees(r.capital)}</td>
                      <td>{r.release_by ? <>{day(r.release_by)}<small>{releasable(r) ? `${r.watch?.days_to_release ?? "?"} days left` : "passed"}</small></> : <span className="muted">No release</span>}</td>
                      <td className="num"><Utilisation booked={r.watch?.booked_to_date} units={r.units} /></td>
                      <td>{r.watch ? <span className={`pill ${r.watch.status}`}>{statusText[r.watch.status]}</span> : "–"}</td>
                      <td className="num"><Link className="button small" to={`/supplier/${r.id}`}>Terms</Link> <Link className="button small" to={`/pricing/${r.id}`}>Price</Link></td>
                    </tr>
                  ))}</tbody>
                </table></div>
              </Section> },
                { key: "places", label: "By destination", content: <div className="grid-2">
                <Section title="Capital by destination" note="Committed capital and the extra profit expected on it">
                  <BarList format={rupees} series={[{ key: "c", label: "Capital", color: "var(--series-1)" }, { key: "p", label: "Extra profit", color: "var(--series-3)" }]}
                    rows={[...all.reduce((m, r) => m.set(r.destination, { c: (m.get(r.destination)?.c ?? 0) + r.capital, p: (m.get(r.destination)?.p ?? 0) + r.incremental_profit }), new Map<string, { c: number; p: number }>())]
                      .sort((a, b) => b[1].c - a[1].c).slice(0, 8).map(([d, v]) => ({ key: d, label: d, values: v }))} />
                </Section>
                <Scorecard rows={all} />
              </div> },
                ...(p.source !== "sample" ? [{ key: "direct", label: "Direct contract candidates", content: <DirectContracts /> }] : []),
              ]} />
            </>
          );
        }}
      </Load>
    </Page>
  );
}
