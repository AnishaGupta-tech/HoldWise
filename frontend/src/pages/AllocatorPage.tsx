import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { type Allocation, type Instrument, note, type Portfolio, request, useApi } from "../api";
import { Icon } from "../components/brand";
import { Donut, type Slice } from "../components/charts";
import { CsvButton, Empty, Figures, Load, Notice, Page, Section, SourceTag, Terms, Waiting } from "../components/ui";
import { downloadCsv, instrumentColor, instrumentName, rupees, share } from "../format";
import { useUser } from "../session";

const shares = [0.25, 0.5, 0.75, 1];

function Compare({ plan, before, label }: { plan: Allocation; before: Allocation; label: (id: string) => string }) {
  const now = new Set(plan.selected), then = new Set(before.selected);
  const added = plan.selected.filter((id) => !then.has(id));
  const dropped = before.selected.filter((id) => !now.has(id));
  const delta = (a: number, b: number) => `${a - b >= 0 ? "+" : "−"}${rupees(Math.abs(a - b))}`;
  return (
    <Section title="Compared with the previous plan" note={`Budget ${rupees(before.budget)} → ${rupees(plan.budget)}`}>
      <table className="plain"><tbody>
        <tr><td>Expected profit above free sale</td><td className={`num ${plan.incremental_profit >= before.incremental_profit ? "up" : "down"}`}>{delta(plan.incremental_profit, before.incremental_profit)}</td></tr>
        <tr><td>Capital used</td><td className="num">{delta(plan.capital, before.capital)}</td></tr>
        <tr><td>Extra profit per extra rupee</td><td className="num">{plan.capital !== before.capital ? ((plan.incremental_profit - before.incremental_profit) / (plan.capital - before.capital)).toFixed(2) : "–"}</td></tr>
      </tbody></table>
      {added.length > 0 && <p style={{ marginTop: 12 }}><span className="pill on_track">Added {added.length}</span> <span className="muted">{added.slice(0, 6).map(label).join(" · ")}{added.length > 6 && " …"}</span></p>}
      {dropped.length > 0 && <p><span className="pill behind">Dropped {dropped.length}</span> <span className="muted">{dropped.slice(0, 6).map(label).join(" · ")}{dropped.length > 6 && " …"}</span></p>}
    </Section>
  );
}

function Frontier({ plan }: { plan: Allocation }) {
  return (
    <Section flush title="Risk-return frontier from the back-test" note="The loss limit tightened step by step on the simulated base world. A row with no profit means no plan met that limit.">
      <div style={{ padding: "0 20px 14px" }}><Notice tone="warn">No risk-return trade-off was found: in every world tested, the profit-maximising plan already had the best achievable worst 5%. This table shows that; it is not evidence that the limit controls risk.</Notice></div>
      <div className="scroll"><table>
        <thead><tr><th className="num">Loss limit (CVaR95)</th><th className="num">Expected profit</th><th className="num">Worst 5% (CVaR95)</th><th className="num">Chance of loss</th><th className="num">Unsold share</th><th className="num">Capital</th></tr></thead>
        <tbody>{plan.frontier.map((f, i) => (
          <tr key={i}><td className="num">{f.risk_limit_cvar95 == null ? "No limit" : rupees(f.risk_limit_cvar95)}</td>
            <td className="num">{rupees(f.expected_incremental_profit)}</td><td className="num">{rupees(f.cvar95_loss)}</td>
            <td className="num">{share(f.probability_of_loss, 1)}</td><td className="num">{share(f.unsold_share_of_units_held, 1)}</td><td className="num">{rupees(f.capital)}</td></tr>
        ))}</tbody>
      </table></div>
    </Section>
  );
}

function Mix({ plan }: { plan: Allocation }) {
  const totals = new Map<Instrument, number>();
  for (const l of plan.lines) totals.set(l.instrument, (totals.get(l.instrument) ?? 0) + l.capital);
  const slices: Slice[] = [...totals].sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ key: k, label: instrumentName[k], value: v, color: instrumentColor[k] }));
  slices.push({ key: "free", label: "Left unspent", value: Math.max(0, plan.budget - plan.capital), color: "var(--surface-3)" });
  return (
    <Section title="Where the budget goes" note="Capital by contract terms">
      <Donut slices={slices} total={plan.budget} format={rupees} center={{ value: share(plan.capital, plan.budget), label: "of budget used" }} />
    </Section>
  );
}

export function AllocatorPage() {
  const user = useUser();
  const allowed = user.role !== "viewer";
  const portfolio = useApi<Portfolio>("/portfolio");
  const [lakh, setLakh] = useState("");
  const [budget, setBudget] = useState<number>();
  const [result, setResult] = useState<Allocation>();
  const [previous, setPrevious] = useState<Allocation>();
  const [error, setError] = useState<string>();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!portfolio.data || budget !== undefined) return;
    const start = Math.round(portfolio.data.budget / 5e5) * 5e5 / 2;
    setBudget(start);
    setLakh(String(start / 1e5));
  }, [portfolio.data, budget]);

  useEffect(() => {
    if (!allowed || budget === undefined) return;
    let stale = false;
    setResult((last) => { if (last) setPrevious(last); return undefined; });
    setError(undefined);
    request<Allocation>("/allocations", { budget })
      .then((value) => { if (!stale) setResult(value); })
      .catch((failure: Error) => { if (!stale) setError(failure.message); });
    return () => { stale = true; };
  }, [budget, allowed]);

  const apply = (value: string) => { setLakh(value); if (Number(value) > 0) setBudget(Number(value) * 1e5); };
  const base = portfolio.data?.budget ?? 0;
  const maxLakh = Math.max(1, Math.ceil((base * 1.5) / 1e5));

  if (!allowed) {
    return <Page title="Allocator" eyebrow="Decide"><Notice tone="warn">Allocation needs the buyer or approver role.</Notice></Page>;
  }

  const known = new Map(portfolio.data?.positions.map((p) => [p.id, p]));
  const label = (id: string) => known.get(id)?.name ?? id;
  const lines = (plan: Allocation) => {
    const rows = [...plan.lines].sort((a, b) => b.incremental_profit - a.incremental_profit);
    if (!rows.length) return <Empty icon="wallet">Nothing fits within this budget.</Empty>;
    const shown = open ? rows : rows.slice(0, 12);
    const top = Math.max(...rows.map((l) => l.incremental_profit), 1);
    return (
      <>
        <div className="scroll"><table>
          <thead><tr><th>Position</th><th>Terms</th><th className="num">Units</th><th className="num">Price</th><th className="num">Capital</th><th className="num">Extra profit</th></tr></thead>
          <tbody>{shown.map((l) => (
            <tr key={l.position_id}>
              <td><Link to={`/positions/${l.position_id}`}>{label(l.position_id)}</Link></td>
              <td><Terms instrument={l.instrument} /></td>
              <td className="num">{l.units}</td>
              <td className="num">{Math.round(l.price_multiplier * 100)}% of list</td>
              <td className="num">{rupees(l.capital)}</td>
              <td className="num"><span className="util" aria-hidden="true"><i style={{ width: `${(Math.max(0, l.incremental_profit) / top) * 100}%` }} /></span>{rupees(l.incremental_profit)}</td>
            </tr>
          ))}</tbody>
        </table></div>
        {rows.length > 12 && <div className="pad"><button className="button small" onClick={() => setOpen(!open)}>{open ? "Show fewer" : `Show all ${rows.length}`}</button></div>}
      </>
    );
  };

  const fill = `${Math.min(100, (Number(lakh || 0) / maxLakh) * 100)}%`;
  return (
    <Page title="Allocator" eyebrow="Decide" lead="Set the most you are willing to commit. The optimiser builds the most profitable plan that never exceeds it.">
      <Section title="Maximum budget" note="Drag, type, or pick a preset. The plan rebuilds when you let go.">
        <form className="budget" onSubmit={(e) => { e.preventDefault(); apply(lakh); }}>
          <div className="budget-row">
            <label className="money"><span>₹</span><input aria-label="Maximum budget in lakh" type="number" min={0.1} step="any" required value={lakh} onChange={(e) => setLakh(e.target.value)} /><span>lakh</span></label>
            <button className="button primary"><Icon name="sparkle" size={15} />Build plan</button>
            <div className="presets">{shares.map((v) => (
              <button type="button" key={v} className="button small" aria-pressed={budget !== undefined && Math.abs(budget - base * v) < 1e5}
                onClick={() => apply(String(Math.round((base * v) / 1e4) / 10))}>{Math.round(v * 100)}% · {rupees(base * v)}</button>
            ))}</div>
          </div>
          <input type="range" min={1} max={maxLakh} step={1} value={Number(lakh) || 0} style={{ ["--fill" as string]: fill }} aria-label="Budget in lakh"
            onChange={(e) => setLakh(e.target.value)} onPointerUp={(e) => apply((e.target as HTMLInputElement).value)} onKeyUp={(e) => apply((e.target as HTMLInputElement).value)} />
          <div className="range-scale"><span>₹1 L</span><span>Portfolio budget {rupees(base)}</span><span>{rupees(maxLakh * 1e5)}</span></div>
        </form>
      </Section>
      {!result && !error && budget !== undefined && <Waiting text="Optimising. The solver stops after about 8 seconds and returns the best plan found." />}
      <Load data={result} error={error}>
        {(plan) => (
          <>
            {plan.solver?.cut_short && (
              <Notice tone="warn" role="alert">
                <b>Plan cut short.</b> The optimiser hit its {plan.solver.time_limit_seconds ?? 8} s limit, so this is the best plan found, not a proven best.
                {plan.solver.mip_gap != null && <> The best possible plan could earn up to {(plan.solver.mip_gap * 100).toFixed(1)}% more.</>}
              </Notice>
            )}
            <Figures items={[
              { label: "Capital used", value: rupees(plan.capital), icon: "wallet", tone: "accent", note: `${share(plan.capital, plan.budget)} of ${rupees(plan.budget)}` },
              { label: "Expected profit above free sale", value: rupees(plan.incremental_profit), icon: "trend", tone: "good", note: `${share(plan.incremental_profit, plan.capital)} return on capital` },
              { label: "Left unspent", value: rupees(plan.budget - plan.capital), icon: "layers" },
              { label: "Positions in plan", value: String(plan.selected.length), icon: "box", note: `${plan.left_out.length} also profitable but left out` },
            ]} />
            <div className="grid-3-1">
              <div>
                {previous && previous.budget !== plan.budget ? <Compare plan={plan} before={previous} label={label} /> : (
                  <Section title="What limits the plan">
                    <div className="notes">
                      {plan.binding.length > 0 ? <p>Stopped by: <b>{plan.binding.join(", ")}</b>.</p> : <p className="muted">No constraint is binding.</p>}
                      {plan.downside != null && plan.risk_limit != null && (
                        <p className="muted">{plan.downside > 0 ? `Loss in the worst 5% of cases: ${rupees(plan.downside)}` : "Profit stays positive in the worst 5% of simulated cases"}. Loss limit set at {rupees(plan.risk_limit)}.
                          {" "}This limit is not evidence of risk control: in every world tested, the profit-maximising plan already had the best achievable worst 5%, so no risk-return trade-off was found (<a href={note("allocation_synthetic.md")} target="_blank" rel="noreferrer">notes</a>).</p>
                      )}
                    </div>
                    <div className="meter" style={{ marginTop: 14 }} role="img" aria-label={`${share(plan.capital, plan.budget)} of budget used`}><i style={{ width: `${Math.min(100, (plan.capital / plan.budget) * 100)}%` }} /></div>
                  </Section>
                )}
              </div>
              <div><Mix plan={plan} /></div>
            </div>
            <Section flush title="In the plan" note={`${plan.lines.length} lines, largest expected profit first`}
              aside={<CsvButton onClick={() => downloadCsv(`plan-${Math.round(plan.budget)}`, ["position_id", "name", "terms", "units", "price_multiplier", "capital", "extra_profit"],
                plan.lines.map((l) => [l.position_id, label(l.position_id), l.instrument, l.units, l.price_multiplier, l.capital, l.incremental_profit]))} />}>{lines(plan)}</Section>
            {plan.frontier.length > 0 && <Frontier plan={plan} />}
            <p className="muted"><SourceTag source={plan.source} /> Method: {plan.method}.{plan.solver && ` Solver: ${plan.solver.status}, ${plan.solver.seconds} s.`}</p>
          </>
        )}
      </Load>
    </Page>
  );
}
