import { useState } from "react";
import { Link } from "react-router-dom";
import { type Instrument, type Monitor, type Portfolio, type Position, useApi } from "../api";
import { Board, byDeadline, PlaceFilter, type Row, shortId } from "../components/Board";
import { SensitivityCard } from "../components/insights";
import { Icon, type IconName } from "../components/brand";
import { BarList, Breakdown, type Slice } from "../components/charts";
import { CsvButton, Empty, Load, Page, Section, Segments, SourceTag, Tabs, Terms } from "../components/ui";
import { day, downloadCsv, instrumentColor, instrumentName, niceTicks, rupees, rupeesShort, share } from "../format";
import { useUser } from "../session";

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
      <Breakdown slices={slices} total={portfolio.budget} format={rupees} />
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

/** The position whose release date comes first. */
function NextUp({ rows, positions }: { rows: Row[]; positions: Position[] }) {
  const next = [...rows].filter((r) => r.days_to_release != null && r.days_to_release >= 0).sort(byDeadline)[0];
  if (!next) return <section className="next"><p className="next-label">Next release date</p><p className="next-none">No held position can still be released.</p></section>;
  const p = positions.find((x) => x.id === next.id);
  return (
    <section className="next">
      <p className="next-label">Next release date<span>{instrumentName[next.instrument]}</span></p>
      <div className="next-main">
        <b className="next-id">{shortId(next.id)}</b>
        <span><b>{next.destination}, week of {day(next.week_start)}</b>
          <small>{next.booked_to_date} booked of {next.units} units{p ? ` · ${rupees(p.capital)} committed` : ""}</small></span>
      </div>
      <div className="next-actions">
        <Link className="button primary" to={`/positions/${next.id}`}><Icon name="clock" size={15} />{next.release_decision_due ? "Decide now" : "Open"} · {next.days_to_release} days left</Link>
        <Link className="button square" to={`/supplier/${next.id}`} aria-label="Contract terms" title="Contract terms"><Icon name="supplier" size={16} /></Link>
        <Link className="button square" to={`/pricing/${next.id}`} aria-label="Price grid" title="Price grid"><Icon name="pricing" size={16} /></Link>
      </div>
    </section>
  );
}

function Stat({ icon, title, to, value, unit, chip, tone }: { icon: IconName; title: string; to: string; value: string; unit?: string; chip: string; tone: "warn" | "good" | "bad" }) {
  return (
    <Link className="stat" to={to}>
      <span className="stat-head"><span className="chip-icon"><Icon name={icon} size={16} /></span>{title}<Icon name="open" size={15} /></span>
      <span className="stat-value"><b>{value}</b>{unit}</span>
      <span className={`pill plain-dot ${tone}`}>{chip}</span>
    </Link>
  );
}

/** One group of bars per travel week, one bar per destination. */
function Weekly({ positions }: { positions: Position[] }) {
  const [measure, setMeasure] = useState<"incremental_profit" | "capital">("incremental_profit");
  const [product, setProduct] = useState<"all" | "hotel" | "air">("all");
  const [picked, setPicked] = useState<string>();
  const list = positions.filter((p) => p.capital > 0 && (product === "all" || p.product === product));
  const places = [...new Set(list.map((p) => p.destination))].sort();
  const weeks = [...new Set(list.map((p) => p.travel_start))].sort();
  const value = (week: string, place: string) => list.filter((p) => p.travel_start === week && p.destination === place).reduce((t, p) => t + p[measure], 0);
  const total = (week: string) => places.reduce((t, d) => t + value(week, d), 0);
  const ticks = niceTicks(0, Math.max(1, ...weeks.flatMap((w) => places.map((d) => value(w, d)))));
  const top = ticks[ticks.length - 1];
  const best = weeks.length ? weeks.reduce((a, b) => (total(a) >= total(b) ? a : b)) : undefined;
  const active = picked && weeks.includes(picked) ? picked : best;
  const short = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const name = measure === "capital" ? "Capital" : "Extra profit";
  return (
    <Section title={`${name} by travel week`} note={`Each bar is one destination: ${places.join(", ")}.`}
      aside={<div className="toolbar">
        <Segments label="Measure" value={measure} onChange={setMeasure} options={[["incremental_profit", "Extra profit"], ["capital", "Capital"]]} />
        <Segments label="Product" value={product} onChange={setProduct} options={[["all", "All"], ["hotel", "Hotels"], ["air", "Air"]]} />
      </div>}>
      {!active ? <Empty icon="calendar">No positions to chart.</Empty> : (
        <>
          <p className="readout" role="status">
            <span>Week of {day(active)}</span><b>{rupees(total(active))}</b>
            <small>{places.map((d) => `${d} ${rupeesShort(value(active, d))}`).join(" · ")}</small>
          </p>
          <div className="weekly">
            <div className="weekly-axis" aria-hidden="true">{[...ticks].reverse().map((t) => <span key={t}>{rupeesShort(t)}</span>)}</div>
            <div className="weekly-plot">
              {weeks.map((w) => (
                <button type="button" key={w} className={w === active ? "on" : undefined} aria-label={`Week of ${day(w)}: ${rupees(total(w))}`}
                  onPointerEnter={() => setPicked(w)} onFocus={() => setPicked(w)} onClick={() => setPicked(w)}>
                  <span className="bars">{places.map((d) => <i key={d} style={{ height: `${(Math.max(0, value(w, d)) / top) * 100}%` }} />)}</span>
                  <small>{short(w)}</small>
                </button>
              ))}
            </div>
          </div>
        </>
      )}
    </Section>
  );
}

type SortKey = "name" | "travel_start" | "units" | "capital" | "incremental_profit";
type View = "all" | "due" | "behind" | "on_track" | "ahead";
const statusText = { behind: "Behind", on_track: "On track", ahead: "Ahead" } as const;

function Positions({ positions, monitor }: { positions: Position[]; monitor?: Monitor }) {
  const [view, setView] = useState<View>("all");
  const [product, setProduct] = useState<"all" | "hotel" | "air">("all");
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const [sort, setSort] = useState<{ key: SortKey; up: boolean }>({ key: "incremental_profit", up: false });
  const watch = new Map(monitor?.positions.map((m) => [m.id, m]));
  const inView = (p: Position, v: View) => v === "all" || (v === "due" ? !!watch.get(p.id)?.release_decision_due : watch.get(p.id)?.status === v);
  const q = query.trim().toLowerCase();
  const matching = positions.filter((p) => inView(p, view) && (product === "all" || p.product === product))
    .filter((p) => !q || `${p.name} ${p.destination}`.toLowerCase().includes(q))
    .sort((a, b) => {
      const x = a[sort.key], y = b[sort.key];
      const order = typeof x === "string" ? x.localeCompare(y as string) : (x as number) - (y as number);
      return sort.up ? order : -order;
    });
  const rows = all ? matching : matching.slice(0, 10);
  const head = (key: SortKey, text: string, num?: boolean) => (
    <th className={num ? "num" : undefined} aria-sort={sort.key === key ? (sort.up ? "ascending" : "descending") : undefined}>
      <button type="button" className="sort" onClick={() => setSort({ key, up: sort.key === key ? !sort.up : key === "name" || key === "travel_start" })}>
        {text}{sort.key === key && <Icon name="down" size={11} />}
      </button>
    </th>
  );
  const views: [View, string, IconName][] = [["all", "All positions", "layers"], ["due", "Release due", "clock"], ["behind", "Behind", "alert"], ["on_track", "On track", "check"], ["ahead", "Ahead", "trend"]];
  return (
    <Section flush title="Positions" note="Status of every position. Select a column heading to sort."
      aside={<div className="toolbar">
        <input type="search" placeholder="Name or destination" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Filter positions" />
        <Segments label="Product" value={product} onChange={setProduct} options={[["all", "All"], ["hotel", "Hotels"], ["air", "Air"]]} />
        <CsvButton onClick={() => downloadCsv("positions", ["id", "name", "destination", "product", "travel_start", "travel_end", "verdict", "terms", "units", "unit_cost", "sell_price", "capital", "extra_profit", "downside_cvar95", "release_by"],
          matching.map((p) => [p.id, p.name, p.destination, p.product, p.travel_start, p.travel_end, p.verdict, p.instrument, p.units, p.unit_cost, p.sell_price, p.capital, p.incremental_profit, p.downside, p.release_by]))} /></div>}>
      {monitor && (
        <div className="filterbar" role="group" aria-label="Status">
          {views.map(([key, text, icon]) => (
            <button type="button" key={key} className={key} aria-pressed={view === key} onClick={() => setView(key)}>
              <span className="chip-icon"><Icon name={icon} size={13} /></span>{text}<em>{positions.filter((p) => inView(p, key)).length}</em>
            </button>
          ))}
        </div>
      )}
      {rows.length === 0 ? <Empty icon="search">No positions match. Choose another status or clear the filter.</Empty> : (
        <div className="scroll">
          <table className="roomy">
            <thead>
              <tr>{head("name", "Position")}{head("travel_start", "Travel")}<th>Terms</th><th>Status</th>{head("units", "Units", true)}
                {head("capital", "Capital", true)}{head("incremental_profit", "Extra profit", true)}<th><span className="sr-only">Open</span></th></tr>
            </thead>
            <tbody>
              {rows.map((p) => {
                const m = watch.get(p.id);
                return (
                  <tr key={p.id}>
                    <td><span className="who-cell"><span className="chip-icon"><Icon name={p.product === "air" ? "plane" : "bed"} size={16} /></span>
                      <span><Link to={`/positions/${p.id}`}>{p.name}</Link><small>{p.destination} · {p.product === "air" ? "Air" : "Hotel"}</small></span></span></td>
                    <td>{day(p.travel_start)}{p.release_by && <small>Release by {day(p.release_by)}</small>}</td>
                    <td><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} /></td>
                    <td>{m ? <span className={`pill ${m.release_decision_due ? "due" : m.status}`}>{m.release_decision_due ? "Release due" : statusText[m.status]}</span> : <span className="muted">–</span>}</td>
                    <td className="num">{p.units || "–"}{m && <small>{m.booked_to_date} booked</small>}</td>
                    <td className="num">{p.capital ? rupees(p.capital) : "–"}</td>
                    <td className="num up">{p.incremental_profit ? rupees(p.incremental_profit) : <span className="muted">–</span>}</td>
                    <td className="num"><Link className="round small" to={`/positions/${p.id}`} aria-label={`Open ${p.name}`}><Icon name="open" size={14} /></Link></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {matching.length > 10 && (
        <p className="table-foot"><button type="button" className="button small" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${matching.length}`}</button></p>
      )}
    </Section>
  );
}

function greeting(hour = new Date().getHours()) {
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

export function PortfolioPage() {
  const user = useUser();
  const { data, error, reload } = useApi<Portfolio>("/portfolio");
  const monitor = useApi<Monitor>("/monitor").data; // the sample engine has no monitor
  const [place, setPlace] = useState("");
  const places = [...new Set(data?.positions.map((p) => p.destination))].sort();
  return (
    <Page title="Dashboard" heading={`${greeting()}, ${user.name.split(" ")[0]}`} tag={data && <SourceTag source={data.source} />}>
      <Load data={data} error={error} retry={reload}>
        {(portfolio) => {
          const positions = portfolio.positions.filter((p) => !place || p.destination === place);
          const rows = monitor?.positions.filter((r) => !place || r.destination === place) ?? [];
          const due = rows.filter((r) => r.release_decision_due).length;
          const profit = place ? positions.reduce((t, p) => t + p.incremental_profit, 0) : portfolio.incremental_profit;
          const capital = place ? positions.reduce((t, p) => t + p.capital, 0) : portfolio.capital;
          return (
            <>
              <div className="filters">
                <PlaceFilter places={places} value={place} onChange={setPlace} />
                <div className="page-actions">
                  <Link className="button" to="/radar"><Icon name="radar" size={15} />Find opportunities</Link>
                  <Link className="button primary" to="/allocator"><Icon name="allocator" size={15} />Plan a budget</Link>
                </div>
              </div>
              <div className={monitor ? "headline" : "headline two"}>
                {monitor && <NextUp rows={rows} positions={positions} />}
                {monitor && <Stat icon="clock" title="Release decisions" to="/monitor" value={String(due)} unit="due" tone={due ? "bad" : "good"} chip="within 14 days" />}
                <Stat icon="trend" title="Extra profit expected" to="/replay" value={rupees(profit)} tone="good" chip={`${share(profit, capital)} return on capital`} />
                <Stat icon="wallet" title="Capital committed" to="/contracts" value={rupees(capital)} tone="warn" chip={place ? `${share(capital, portfolio.capital)} of all capital` : `${share(capital, portfolio.budget)} of budget`} />
              </div>
              {monitor && <Board rows={rows} />}
              <Weekly positions={positions} />
              <Positions positions={positions} monitor={monitor} />
              <Tabs label="Dashboard detail" tabs={[
                { key: "risk", label: "Risk and budget", content: <div className="grid-3-1"><RiskReward positions={positions} /><Budget portfolio={portfolio} /></div> },
                ...(portfolio.source !== "sample" ? [{ key: "sensitivity", label: "Sensitivity", content: <SensitivityCard /> }] : []),
              ]} />
            </>
          );
        }}
      </Load>
    </Page>
  );
}
