import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { type Allocation, type Portfolio, request, useApi } from "../api";
import { Figures, Load, Page } from "../components/ui";
import { rupees } from "../format";

export function AllocatorPage() {
  const portfolio = useApi<Portfolio>("/portfolio");
  const [lakh, setLakh] = useState("20");
  const [budget, setBudget] = useState(2_000_000);
  const [result, setResult] = useState<Allocation>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    let stale = false;
    setError(undefined);
    request<Allocation>("/allocations", { budget })
      .then((value) => { if (!stale) setResult(value); })
      .catch((failure: Error) => { if (!stale) setError(failure.message); });
    return () => { stale = true; };
  }, [budget]);

  const name = (id: string) => portfolio.data?.positions.find((p) => p.id === id)?.name ?? id;
  const list = (ids: string[], empty: string) => ids.length
    ? <ul className="reasons">{ids.map((id) => <li key={id}><Link to={`/positions/${id}`}>{name(id)}</Link></li>)}</ul>
    : <p className="muted">{empty}</p>;

  return (
    <Page title="Allocator" lead="Enter the maximum budget. The plan never exceeds it.">
      <form className="decide" onSubmit={(e) => { e.preventDefault(); const value = Number(lakh) * 1e5; if (value > 0) setBudget(value); }}>
        <label>Maximum budget, ₹ lakh<input type="number" min={0.1} step="any" required value={lakh} onChange={(e) => setLakh(e.target.value)} /></label>
        <button className="primary">Allocate</button>
      </form>
      <Load data={result} error={error}>
        {(plan) => (
          <>
            <Figures items={[
              { label: "Capital used", value: rupees(plan.capital), note: `of ${rupees(plan.budget)}` },
              { label: "Expected profit above free sale", value: rupees(plan.incremental_profit) },
            ]} />
            <p className="muted">Method: {plan.method}. The optimiser will replace this.</p>
            <section><h2>In the plan</h2>{list(plan.selected, "Nothing fits within this budget.")}</section>
            <section><h2>Left out</h2>{list(plan.left_out, "Every candidate fits.")}</section>
          </>
        )}
      </Load>
    </Page>
  );
}
