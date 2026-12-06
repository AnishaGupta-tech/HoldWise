import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { type Allocation, type Portfolio, request, useApi } from "../api";
import { Figures, Load, Page, Section, Terms } from "../components/ui";
import { rupees, share } from "../format";
import { useUser } from "../session";

const shares = [0.25, 0.5, 0.75, 1];

export function AllocatorPage() {
  const user = useUser();
  const allowed = user.role !== "viewer";
  const portfolio = useApi<Portfolio>("/portfolio");
  const [lakh, setLakh] = useState("");
  const [budget, setBudget] = useState<number>();
  const [result, setResult] = useState<Allocation>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (!portfolio.data || budget !== undefined) return;
    const start = Math.round(portfolio.data.budget / 5e5) * 5e5 / 2;
    setBudget(start);
    setLakh(String(start / 1e5));
  }, [portfolio.data, budget]);

  useEffect(() => {
    if (!allowed || budget === undefined) return;
    let stale = false;
    setResult(undefined);
    setError(undefined);
    request<Allocation>("/allocations", { budget })
      .then((value) => { if (!stale) setResult(value); })
      .catch((failure: Error) => { if (!stale) setError(failure.message); });
    return () => { stale = true; };
  }, [budget, allowed]);

  const apply = (value: string) => { setLakh(value); if (Number(value) > 0) setBudget(Number(value) * 1e5); };
  const base = portfolio.data?.budget ?? 0;

  if (!allowed) {
    return <Page title="Allocator" eyebrow="Decide"><div className="notice">Allocation needs the buyer or approver role.</div></Page>;
  }

  const known = new Map(portfolio.data?.positions.map((p) => [p.id, p]));
  const label = (id: string) => known.get(id)?.name ?? id;
  const [open, setOpen] = useState(false);
  const lines = (plan: Allocation) => {
    const rows = [...plan.lines].sort((a, b) => b.incremental_profit - a.incremental_profit);
    if (!rows.length) return <p className="muted pad">Nothing fits within this budget.</p>;
    const shown = open ? rows : rows.slice(0, 12);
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
              <td className="num">{rupees(l.incremental_profit)}</td>
            </tr>
          ))}</tbody>
        </table></div>
        {rows.length > 12 && <div className="pad"><button className="button" onClick={() => setOpen(!open)}>{open ? "Show fewer" : `Show all ${rows.length}`}</button></div>}
      </>
    );
  };

  return (
    <Page title="Allocator" eyebrow="Decide" lead="Set the most you are willing to commit. The plan never exceeds it.">
      <Section title="Maximum budget">
        <form className="budget" onSubmit={(e) => { e.preventDefault(); apply(lakh); }}>
          <label className="money"><span>₹</span><input aria-label="Maximum budget in lakh" type="number" min={0.1} step="any" required value={lakh} onChange={(e) => setLakh(e.target.value)} /><span>lakh</span></label>
          <button className="button primary">Build plan</button>
          <div className="presets">{shares.map((v) => (
            <button type="button" key={v} className="button" aria-pressed={budget !== undefined && Math.abs(budget - base * v) < 1e5}
              onClick={() => apply(String(Math.round((base * v) / 1e4) / 10))}>{Math.round(v * 100)}% of {rupees(base)}</button>
          ))}</div>
        </form>
      </Section>
      {!result && !error && budget !== undefined && <p className="muted" role="status">Optimising. This can take up to a minute the first time.</p>}
      <Load data={result} error={error}>
        {(plan) => (
          <>
            <Figures items={[
              { label: "Capital used", value: rupees(plan.capital), note: `${share(plan.capital, plan.budget)} of ${rupees(plan.budget)}` },
              { label: "Expected profit above free sale", value: rupees(plan.incremental_profit), tone: "good" },
              { label: "Left unspent", value: rupees(plan.budget - plan.capital) },
              { label: "Positions in plan", value: String(plan.selected.length), note: `${plan.left_out.length} also profitable but left out` },
            ]} />
            <div className="notes muted">
              {plan.binding.length > 0 && <p>Stopped by: {plan.binding.join(", ")}.</p>}
              {plan.downside != null && plan.risk_limit != null && (
                <p>{plan.downside > 0 ? `Loss in the worst 5% of cases: ${rupees(plan.downside)}` : "Profit stays positive in the worst 5% of simulated cases"}. Loss limit set at {rupees(plan.risk_limit)}.</p>
              )}
            </div>
            <div className="meter" role="img" aria-label={`${share(plan.capital, plan.budget)} of budget used`}><i style={{ width: `${Math.min(100, (plan.capital / plan.budget) * 100)}%` }} /></div>
            <Section flush title="In the plan" note={`${plan.lines.length} lines, largest expected profit first`}>{lines(plan)}</Section>
            <p className="muted">Method: {plan.method}.</p>
          </>
        )}
      </Load>
    </Page>
  );
}
