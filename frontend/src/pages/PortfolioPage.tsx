import { useState } from "react";
import { Link } from "react-router-dom";
import { type Instrument, type Monitor, type Portfolio, type Position, useApi } from "../api";
import { Inbox } from "../components/Inbox";
import { SensitivityCard } from "../components/insights";
import { Icon } from "../components/brand";
import { BarList, Donut, type Slice } from "../components/charts";
import { CsvButton, Empty, Figures, Load, Page, Section, Segments, SourceTag, Terms } from "../components/ui";
import { day, daysBetween, downloadCsv, instrumentColor, instrumentName, rupees, share } from "../format";

const placeColors = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];

function Budget({ portfolio }: { portfolio: Portfolio }) {
  const [by, setBy] = useState<"terms" | "place">("terms");
  const held = portfolio.positions.filter((p) => p.capital > 0);
  let slices: Slice[];
  if (by === "terms") {
    const totals = new Map<Instrument, number>();
    for (const p of held) totals.set(p.instrument, (totals.get(p.instrument) ?? 0) + p.capital);
    slices = [...totals].sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ key: k, label: instrumentName[k], value: v, color: instrumentColor[k] }));
  } else {
    const totals = new Map<string, number>();
    for (const p of held) totals.set(p.destination, (totals.get(p.destination) ?? 0) + p.capital);
    const ranked = [...totals].sort((a, b) => b[1] - a[1]);
    // Four named destinations at most; the rest fold into "Other" so no colour is ever generated.
    slices = ranked.slice(0, 4).map(([k, v], i) => ({ key: k, label: k, value: v, color: placeColors[i] }));
    const rest = ranked.slice(4).reduce((t, [, v]) => t + v, 0);
    if (rest > 0) slices.push({ key: "other", label: `Other (${ranked.length - 4})`, value: rest, color: "var(--series-neutral)" });
  }
  slices.push({ key: "free", label: "Uncommitted", value: Math.max(0, portfolio.budget - portfolio.capital), color: "var(--surface-3)" });
  return (
    <Section title="Budget use" note={`${share(portfolio.capital, portfolio.budget)} of ${rupees(portfolio.budget)} committed`}
      aside={<Segments label="Group by" value={by} onChange={setBy} options={[["terms", "Terms"], ["place", "Destination"]]} />}>
      <Donut slices={slices} total={portfolio.budget} format={rupees} center={{ value: share(portfolio.capital, portfolio.budget), label: "committed" }} />
    </Section>
  );
}

function Releases({ portfolio }: { portfolio: Portfolio }) {
  const due = portfolio.positions.filter((p) => p.release_by && daysBetween(portfolio.as_of, p.release_by) >= 0)
    .sort((a, b) => a.release_by!.localeCompare(b.release_by!));
  const shown = due.slice(0, 5);
  return (
    <Section title="Upcoming release deadlines" note="Last dates to hand inventory back"
      aside={due.length > shown.length && <Link className="button small ghost" to="/contracts">All {due.length}<Icon name="arrow" size={13} /></Link>}>
      {shown.length === 0 ? <Empty icon="clock">No release dates ahead.</Empty> : (
        <ol className="timeline">
          {shown.map((p) => {
            const left = daysBetween(portfolio.as_of, p.release_by!);
            return (
              <li key={p.id} className={left <= 30 ? "soon" : ""}>
                <Link to={`/positions/${p.id}`}>
                  <span className="days">{left}<small>days</small></span>
                  <div><b>{p.name}</b><small>{day(p.release_by!)} · {rupees(p.capital)} committed</small></div>
                </Link>
              </li>
            );
          })}
        </ol>
      )}
    </Section>
  );
}

function RiskReward({ positions }: { positions: Position[] }) {
  const rows = positions.filter((p) => p.incremental_profit || p.downside)
    .sort((a, b) => b.incremental_profit - a.incremental_profit).slice(0, 8);
  return (
    <Section title="Reward against risk" note={`Top ${rows.length} positions by expected profit above free sale, with the average loss in their worst 5% of outcomes`}
      aside={<ul className="legend"><li><i style={{ background: "var(--series-1)" }} />Extra profit</li><li><i style={{ background: "var(--series-2)" }} />Downside</li></ul>}>
      <BarList format={rupees} series={[{ key: "profit", label: "Extra profit", color: "var(--series-1)" }, { key: "down", label: "Downside (worst 5%)", color: "var(--series-2)" }]}
        rows={rows.map((p) => ({ key: p.id, label: p.name, to: `/positions/${p.id}`, sub: `${instrumentName[p.instrument]} · ${p.units} units`, values: { profit: p.incremental_profit, down: p.downside } }))} />
    </Section>
  );
}

function Positions({ positions }: { positions: Position[] }) {
  const [filter, setFilter] = useState<"all" | "hotel" | "air">("all");
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const q = query.trim().toLowerCase();
  const matching = positions.filter((p) => filter === "all" || p.product === filter)
    .filter((p) => !q || `${p.name} ${p.destination}`.toLowerCase().includes(q))
    .sort((a, b) => b.incremental_profit - a.incremental_profit);
  const rows = all ? matching : matching.slice(0, 12);
  return (
    <Section flush title="All positions" note={`${matching.length} positions, largest expected profit first`}
      aside={<div className="toolbar">
        <input type="search" placeholder="Filter by name or destination" value={query} onChange={(e) => setQuery(e.target.value)} style={{ width: 230, height: 30, fontSize: 13 }} aria-label="Filter positions" />
        <Segments label="Product" value={filter} onChange={setFilter} options={[["all", "All"], ["hotel", "Hotels"], ["air", "Air"]]} />
        <CsvButton onClick={() => downloadCsv("positions", ["id", "name", "destination", "product", "travel_start", "travel_end", "verdict", "terms", "units", "unit_cost", "sell_price", "capital", "extra_profit", "downside_cvar95", "release_by"],
          matching.map((p) => [p.id, p.name, p.destination, p.product, p.travel_start, p.travel_end, p.verdict, p.instrument, p.units, p.unit_cost, p.sell_price, p.capital, p.incremental_profit, p.downside, p.release_by]))} /></div>}>
      {rows.length === 0 ? <Empty icon="search">No positions match.</Empty> : (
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
                  <td className="num up">{p.incremental_profit ? rupees(p.incremental_profit) : <span className="muted">–</span>}</td>
                  <td className="num">{p.downside ? rupees(p.downside) : <span className="muted">–</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {matching.length > 12 && (
        <div className="pad"><button className="button small" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${matching.length}`}</button></div>
      )}
    </Section>
  );
}

function Today() {
  const { data } = useApi<Monitor>("/monitor");
  if (!data) return null; // the sample engine has no monitor
  return (
    <Section title="Needs a decision" note={`From the position monitor, as of ${day(data.as_of)}`}
      aside={<Link className="button small ghost" to="/monitor">Open monitor<Icon name="arrow" size={13} /></Link>}>
      <Inbox monitor={data} limit={4} />
    </Section>
  );
}

export function PortfolioPage() {
  const { data, error, reload } = useApi<Portfolio>("/portfolio");
  return (
    <Page title="Portfolio" eyebrow={<>Overview {data && <SourceTag source={data.source} />}</>} lead={data ? `Your inventory positions against the budget, as of ${day(data.as_of)}.` : "Inventory positions against the budget"}
      actions={<><Link className="button" to="/radar"><Icon name="radar" size={15} />Find opportunities</Link><Link className="button primary" to="/allocator"><Icon name="allocator" size={15} />Plan a budget</Link></>}>
      <Load data={data} error={error} retry={reload}>
        {(portfolio) => (
          <>
            <Figures items={[
              { label: "Capital committed", value: rupees(portfolio.capital), icon: "wallet", tone: "accent", note: `of ${rupees(portfolio.budget)} budget` },
              { label: "Expected profit above free sale", value: rupees(portfolio.incremental_profit), tone: "good", icon: "trend",
                note: `${share(portfolio.incremental_profit, portfolio.capital)} return on committed capital` },
              portfolio.downside > 0
                ? { label: "Loss in worst 5% of cases", value: rupees(portfolio.downside), tone: "risk" as const, icon: "shield" as const, note: "Whole portfolio" }
                : { label: "Loss in worst 5% of cases", value: "None", icon: "shield" as const, note: "Profit stays positive in simulation" },
              { label: "Budget still free", value: rupees(portfolio.budget - portfolio.capital), icon: "layers", note: "Available to allocate" },
            ]} />
            <div className="grid-3-1">
              <div><RiskReward positions={portfolio.positions} /></div>
              <div><Budget portfolio={portfolio} /></div>
            </div>
            <div className="grid-2 stretch">
              <Today />
              <Releases portfolio={portfolio} />
            </div>
            <Positions positions={portfolio.positions} />
            {portfolio.source !== "sample" && <SensitivityCard />}
          </>
        )}
      </Load>
    </Page>
  );
}
