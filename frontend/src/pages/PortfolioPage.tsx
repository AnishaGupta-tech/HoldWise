import { useState } from "react";
import { Link } from "react-router-dom";
import { type Instrument, type Portfolio, type Position, useApi } from "../api";
import { Figures, Load, Page, Section, Segments, Terms } from "../components/ui";
import { day, daysBetween, instrumentColor, instrumentName, rupees, share } from "../format";

function Budget({ portfolio }: { portfolio: Portfolio }) {
  const totals = new Map<Instrument, number>();
  for (const p of portfolio.positions) {
    if (p.capital > 0) totals.set(p.instrument, (totals.get(p.instrument) ?? 0) + p.capital);
  }
  const rows = [...totals].sort((a, b) => b[1] - a[1]);
  return (
    <Section title="Budget use" note={`${share(portfolio.capital, portfolio.budget)} of ${rupees(portfolio.budget)} committed`}>
      <div className="stack" role="img" aria-label={`${rupees(portfolio.capital)} of ${rupees(portfolio.budget)} committed`}>
        {rows.map(([kind, value]) => (
          <span key={kind} title={`${instrumentName[kind]}: ${rupees(value)}`}
            style={{ width: `${(value / portfolio.budget) * 100}%`, background: instrumentColor[kind] }} />
        ))}
      </div>
      <table className="plain">
        <tbody>
          {rows.map(([kind, value]) => (
            <tr key={kind}><td><Terms instrument={kind} /></td><td className="num">{rupees(value)}</td>
              <td className="num muted">{share(value, portfolio.budget)}</td></tr>
          ))}
          <tr><td><span className="terms"><i className="free" />Uncommitted</span></td>
            <td className="num">{rupees(portfolio.budget - portfolio.capital)}</td>
            <td className="num muted">{share(portfolio.budget - portfolio.capital, portfolio.budget)}</td></tr>
        </tbody>
      </table>
    </Section>
  );
}

function Releases({ portfolio }: { portfolio: Portfolio }) {
  const due = portfolio.positions
    .filter((p) => p.release_by)
    .sort((a, b) => a.release_by!.localeCompare(b.release_by!));
  const shown = due.slice(0, 6);
  return (
    <Section title="Release deadlines" note={due.length > shown.length ? `Next ${shown.length} of ${due.length}` : "Last dates to hand inventory back"}>
      <ol className="timeline">
        {shown.map((p) => {
          const left = daysBetween(portfolio.as_of, p.release_by!);
          return (
            <li key={p.id} className={left <= 30 && left >= 0 ? "soon" : ""}>
              {left >= 0 ? <b>{left}<small>days</small></b> : <b className="past">Passed<small>{-left} days ago</small></b>}
              <div><Link to={`/positions/${p.id}`}>{p.name}</Link><small>{day(p.release_by!)} · {rupees(p.capital)} committed</small></div>
            </li>
          );
        })}
        {due.length === 0 && <li className="muted">No releasable positions.</li>}
      </ol>
    </Section>
  );
}

function RiskReward({ positions }: { positions: Position[] }) {
  const rows = positions.filter((p) => p.incremental_profit || p.downside)
    .sort((a, b) => b.incremental_profit - a.incremental_profit).slice(0, 8);
  const top = Math.max(1, ...rows.flatMap((p) => [p.incremental_profit, p.downside]));
  const width = (value: number) => `${(Math.max(value, 0) / top) * 100}%`;
  return (
    <Section title="Reward against risk" note={`Largest ${rows.length} positions by expected profit above free sale`}
      aside={<ul className="legend"><li><i style={{ background: "var(--series-1)" }} />Extra profit</li><li><i style={{ background: "var(--series-2)" }} />Downside</li></ul>}>
      <ul className="bars">
        {rows.map((p) => (
          <li key={p.id}>
            <Link to={`/positions/${p.id}`}>{p.name}</Link>
            <div>
              <span title="Extra profit"><i style={{ width: width(p.incremental_profit), background: "var(--series-1)" }} /><em>{rupees(p.incremental_profit)}</em></span>
              <span title="Downside"><i style={{ width: width(p.downside), background: "var(--series-2)" }} /><em>{rupees(p.downside)}</em></span>
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Positions({ positions }: { positions: Position[] }) {
  const [filter, setFilter] = useState<"all" | "hotel" | "air">("all");
  const [all, setAll] = useState(false);
  const matching = positions.filter((p) => filter === "all" || p.product === filter)
    .sort((a, b) => b.incremental_profit - a.incremental_profit);
  const rows = all ? matching : matching.slice(0, 15);
  return (
    <Section flush title="Positions" note={`${rows.length} of ${matching.length}, largest expected profit first`}
      aside={<Segments label="Product" value={filter} onChange={setFilter} options={[["all", "All"], ["hotel", "Hotels"], ["air", "Air"]]} />}>
      <div className="scroll">
        <table>
          <thead>
            <tr><th>Position</th><th>Travel</th><th>Terms</th><th className="num">Units</th>
              <th className="num">Capital</th><th className="num">Extra profit</th><th className="num">Downside</th></tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id}>
                <td><Link to={`/positions/${p.id}`}>{p.name}</Link><small>{p.destination} · {p.product === "air" ? "Air" : "Hotel"}</small></td>
                <td>{day(p.travel_start)}</td>
                <td><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} /></td>
                <td className="num">{p.units || "–"}</td>
                <td className="num">{p.capital ? rupees(p.capital) : "–"}</td>
                <td className="num">{p.incremental_profit ? rupees(p.incremental_profit) : "–"}</td>
                <td className="num">{p.downside ? rupees(p.downside) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {matching.length > 15 && (
        <div className="pad"><button className="button" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${matching.length}`}</button></div>
      )}
    </Section>
  );
}

export function PortfolioPage() {
  const { data, error, reload } = useApi<Portfolio>("/portfolio");
  return (
    <Page title="Portfolio" eyebrow="Overview" lead={data ? `Position as of ${day(data.as_of)}` : "Inventory positions against the budget"}
      actions={<Link className="button primary" to="/allocator">Plan a budget</Link>}>
      <Load data={data} error={error} retry={reload}>
        {(portfolio) => (
          <>
            <Figures items={[
              { label: "Capital committed", value: rupees(portfolio.capital), note: `of ${rupees(portfolio.budget)} budget` },
              { label: "Expected profit above free sale", value: rupees(portfolio.incremental_profit), tone: "good",
                note: `${share(portfolio.incremental_profit, portfolio.capital)} on committed capital` },
              portfolio.downside > 0
                ? { label: "Loss in worst 5% of cases", value: rupees(portfolio.downside), tone: "risk" as const, note: "Whole portfolio" }
                : { label: "Loss in worst 5% of cases", value: "None", note: "Profit stays positive in simulation" },
              { label: "Budget still free", value: rupees(portfolio.budget - portfolio.capital), note: "Available to allocate" },
            ]} />
            <div className="columns">
              <Budget portfolio={portfolio} />
              <Releases portfolio={portfolio} />
            </div>
            <RiskReward positions={portfolio.positions} />
            <Positions positions={portfolio.positions} />
          </>
        )}
      </Load>
    </Page>
  );
}
