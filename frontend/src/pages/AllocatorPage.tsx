import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { type Allocation, type Portfolio, request, useApi } from "../api";
import { Figures, Load, Page, Section, Terms } from "../components/ui";
import { rupees, share } from "../format";
import { useUser } from "../session";

const presets = [10, 20, 35, 50];

export function AllocatorPage() {
  const user = useUser();
  const allowed = user.role !== "viewer";
  const portfolio = useApi<Portfolio>("/portfolio");
  const [lakh, setLakh] = useState("20");
  const [budget, setBudget] = useState(2_000_000);
  const [result, setResult] = useState<Allocation>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (!allowed) return;
    let stale = false;
    setError(undefined);
    request<Allocation>("/allocations", { budget })
      .then((value) => { if (!stale) setResult(value); })
      .catch((failure: Error) => { if (!stale) setError(failure.message); });
    return () => { stale = true; };
  }, [budget, allowed]);

  const apply = (value: string) => { setLakh(value); if (Number(value) > 0) setBudget(Number(value) * 1e5); };

  if (!allowed) {
    return <Page title="Allocator" eyebrow="Decide"><div className="notice">Allocation needs the buyer or approver role.</div></Page>;
  }

  const table = (ids: string[], empty: string) => {
    const rows = ids.map((id) => portfolio.data?.positions.find((p) => p.id === id)).filter((p) => p !== undefined);
    if (!ids.length) return <p className="muted pad">{empty}</p>;
    return (
      <div className="scroll"><table>
        <thead><tr><th>Position</th><th>Terms</th><th className="num">Capital</th><th className="num">Extra profit</th><th className="num">Per ₹100</th></tr></thead>
        <tbody>{rows.map((p) => (
          <tr key={p.id}>
            <td><Link to={`/positions/${p.id}`}>{p.name}</Link><small>{p.destination}</small></td>
            <td><Terms instrument={p.instrument} /></td>
            <td className="num">{rupees(p.capital)}</td>
            <td className="num">{rupees(p.incremental_profit)}</td>
            <td className="num">{p.capital ? `₹${((p.incremental_profit / p.capital) * 100).toFixed(0)}` : "–"}</td>
          </tr>
        ))}</tbody>
      </table></div>
    );
  };

  return (
    <Page title="Allocator" eyebrow="Decide" lead="Set the most you are willing to commit. The plan never exceeds it.">
      <Section title="Maximum budget">
        <form className="budget" onSubmit={(e) => { e.preventDefault(); apply(lakh); }}>
          <label className="money"><span>₹</span><input aria-label="Maximum budget in lakh" type="number" min={0.1} step="any" required value={lakh} onChange={(e) => setLakh(e.target.value)} /><span>lakh</span></label>
          <button className="button primary">Build plan</button>
          <div className="presets">{presets.map((v) => (
            <button type="button" key={v} className="button" aria-pressed={budget === v * 1e5} onClick={() => apply(String(v))}>₹{v} L</button>
          ))}</div>
        </form>
      </Section>
      <Load data={result} error={error}>
        {(plan) => (
          <>
            <Figures items={[
              { label: "Capital used", value: rupees(plan.capital), note: `${share(plan.capital, plan.budget)} of ${rupees(plan.budget)}` },
              { label: "Expected profit above free sale", value: rupees(plan.incremental_profit), tone: "good" },
              { label: "Left unspent", value: rupees(plan.budget - plan.capital) },
              { label: "Positions in plan", value: String(plan.selected.length), note: `${plan.left_out.length} left out` },
            ]} />
            <div className="meter" role="img" aria-label={`${share(plan.capital, plan.budget)} of budget used`}><i style={{ width: `${Math.min(100, (plan.capital / plan.budget) * 100)}%` }} /></div>
            <Section flush title="In the plan">{table(plan.selected, "Nothing fits within this budget.")}</Section>
            <Section flush title="Left out">{table(plan.left_out, "Every candidate fits.")}</Section>
            <p className="muted">Method: {plan.method}. The optimiser will replace this.</p>
          </>
        )}
      </Load>
    </Page>
  );
}
