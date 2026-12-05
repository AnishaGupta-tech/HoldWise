import { Link } from "react-router-dom";
import { type Instrument, type Portfolio, useApi } from "../api";
import { Figures, Load, Page, Terms } from "../components/ui";
import { day, daysBetween, instrumentColor, instrumentName, rupees } from "../format";

function Capital({ portfolio }: { portfolio: Portfolio }) {
  const totals = new Map<Instrument, number>();
  for (const p of portfolio.positions) {
    if (p.capital > 0) totals.set(p.instrument, (totals.get(p.instrument) ?? 0) + p.capital);
  }
  return (
    <section>
      <h2>Budget use</h2>
      <div className="stack" role="img" aria-label={`${rupees(portfolio.capital)} of ${rupees(portfolio.budget)} committed`}>
        {[...totals].map(([kind, value]) => (
          <span key={kind} title={`${instrumentName[kind]}: ${rupees(value)}`}
            style={{ width: `${(value / portfolio.budget) * 100}%`, background: instrumentColor[kind] }} />
        ))}
      </div>
      <ul className="legend">
        {[...totals].map(([kind, value]) => (
          <li key={kind}><i style={{ background: instrumentColor[kind] }} /> {instrumentName[kind]} {rupees(value)}</li>
        ))}
        <li><i className="key-free" /> Uncommitted {rupees(portfolio.budget - portfolio.capital)}</li>
      </ul>
    </section>
  );
}

export function PortfolioPage() {
  const { data, error, reload } = useApi<Portfolio>("/portfolio");
  return (
    <Page title="Portfolio" lead="Inventory positions against the budget.">
      <Load data={data} error={error} retry={reload}>
        {(portfolio) => {
          const due = portfolio.positions
            .filter((p) => p.release_by)
            .sort((a, b) => a.release_by!.localeCompare(b.release_by!));
          return (
            <>
              <Figures items={[
                { label: "Capital committed", value: rupees(portfolio.capital), note: `of ${rupees(portfolio.budget)}` },
                { label: "Expected profit above free sale", value: rupees(portfolio.incremental_profit) },
                { label: "Loss in worst 5% of cases", value: rupees(portfolio.downside), note: "Sum of positions" },
              ]} />
              <Capital portfolio={portfolio} />
              <section>
                <h2>Positions</h2>
                <div className="scroll">
                  <table>
                    <thead>
                      <tr><th>Position</th><th>Travel</th><th>Terms</th><th className="num">Units</th>
                        <th className="num">Capital</th><th className="num">Extra profit</th><th className="num">Downside</th></tr>
                    </thead>
                    <tbody>
                      {portfolio.positions.map((p) => (
                        <tr key={p.id}>
                          <td><Link to={`/positions/${p.id}`}>{p.name}</Link><small>{p.destination}, {p.product}</small></td>
                          <td>{day(p.travel_start)}</td>
                          <td><Terms instrument={p.instrument} abstain={p.verdict === "abstain"} /></td>
                          <td className="num">{p.units}</td>
                          <td className="num">{rupees(p.capital)}</td>
                          <td className="num">{rupees(p.incremental_profit)}</td>
                          <td className="num">{rupees(p.downside)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
              <section>
                <h2>Release dates</h2>
                <ol className="dates">
                  {due.map((p) => (
                    <li key={p.id}>
                      <b>{daysBetween(portfolio.as_of, p.release_by!)} days</b>
                      <Link to={`/positions/${p.id}`}>{p.name}</Link>
                      <span>{day(p.release_by!)}</span>
                    </li>
                  ))}
                </ol>
              </section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
