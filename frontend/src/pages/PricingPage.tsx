import { Link, useNavigate, useParams } from "react-router-dom";
import { type Portfolio, type Pricing, note, useApi } from "../api";
import { Columns } from "../components/charts";
import { CsvButton, Figures, Load, Notice, Page, PositionPicker, Section, SourceTag, Waiting } from "../components/ui";
import { downloadCsv, instrumentName, rupees, rupeesShort } from "../format";

function Grid({ p }: { p: Pricing }) {
  if (p.error || !p.elasticity || !p.recommended) {
    return <Notice tone="warn">No price grid for this position: {p.error ?? "no elasticity estimate"}.</Notice>;
  }
  const e = p.elasticity;
  const best = p.recommended.price_multiplier;
  return (
    <>
      {/* The caution is shown word for word. */}
      <Notice tone="warn"><b>Caution.</b> {p.caution}{" "}
        <a href={note("elasticity_synthetic.md")} target="_blank" rel="noreferrer">Elasticity note</a>.</Notice>
      <Figures items={[
        { label: "Recommended price", value: rupees(p.recommended.price), icon: "pricing", note: `${Math.round(best * 100)}% of list (${rupees(p.list_price ?? 0)})`, tone: "good" },
        { label: "Expected profit at that price", value: rupees(p.recommended.expected_profit), icon: "trend", tone: "accent", note: `10–90%: ${rupees(p.recommended.profit_p10)} to ${rupees(p.recommended.profit_p90)}` },
        { label: "Price elasticity", value: e.estimate.toFixed(2), icon: "models", note: `95% interval ${e.ci95[0].toFixed(2)} to ${e.ci95[1].toFixed(2)}, from ${e.nights} nights` },
        { label: "Held on", value: p.instrument ? instrumentName[p.instrument] : "–", icon: "contracts", note: `${p.qty_per_night ?? 0} units a night` },
      ]} />
      <Section title="Expected profit by selling price" note="Bars show expected profit over free sale; whiskers show the 10th to 90th percentile. The recommended price is highlighted.">
        <Columns valueLabel="Expected profit" format={rupees} axisFormat={rupeesShort}
          data={p.grid.map((g) => ({ key: String(g.price_multiplier), label: `${Math.round(g.price_multiplier * 100)}%`, sub: rupees(g.price), value: g.expected_profit, low: g.profit_p10, high: g.profit_p90, highlight: g.price_multiplier === best }))} />
      </Section>
      <Section flush title="Price grid" note="Profit is over free sale on the plan's demand scenarios." aside={<div className="toolbar"><SourceTag source={p.source} /><CsvButton onClick={() => downloadCsv(`pricing-${p.position_id}`,
        ["price_multiplier", "price", "expected_units", "expected_profit", "profit_p10", "profit_p90"],
        p.grid.map((g) => [g.price_multiplier, g.price, g.expected_units, g.expected_profit, g.profit_p10, g.profit_p90]))} /></div>}>
        <div className="scroll"><table>
          <thead><tr><th>Price</th><th className="num">Expected units sold</th><th className="num">Expected profit</th><th className="num">10th percentile</th><th className="num">90th percentile</th></tr></thead>
          <tbody>{p.grid.map((g) => (
            <tr key={g.price_multiplier} className={g.price_multiplier === best ? "current" : undefined}>
              <td>{rupees(g.price)}<small>{Math.round(g.price_multiplier * 100)}% of list{g.price_multiplier === best && " · recommended"}</small></td>
              <td className="num">{g.expected_units}</td>
              <td className="num">{rupees(g.expected_profit)}</td>
              <td className="num">{rupees(g.profit_p10)}</td>
              <td className="num">{rupees(g.profit_p90)}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </Section>
      <p className="muted">Method: {e.method}.</p>
    </>
  );
}

export function PricingPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const portfolio = useApi<Portfolio>("/portfolio");
  const first = portfolio.data?.positions.find((p) => p.instrument !== "free_sale" && p.verdict === "recommend")?.id;
  const lot = id || first || "";
  const { data, error, reload } = useApi<Pricing>(lot ? `/positions/${lot}/pricing` : null);
  const current = data?.position_id === lot ? data : undefined;
  return (
    <Page title="Pricing desk" eyebrow="Decide"
      lead="Expected units and profit at each selling price, from the estimated price elasticity."
      actions={lot && <Link className="button" to={`/positions/${lot}`}>Open position</Link>}>
      <PositionPicker value={lot} onChange={(next) => navigate(`/pricing/${next}`)} />
      {lot && !current && !error && <Waiting text="Pricing this position…" />}
      {lot && (current || error) && <Load data={current} error={error} retry={reload}>{(p) => <Grid p={p} />}</Load>}
    </Page>
  );
}
