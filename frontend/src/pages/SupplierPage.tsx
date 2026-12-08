import { Link, useNavigate, useParams } from "react-router-dom";
import { type NegotiationBrief, note, type Portfolio, type TermValue, useApi } from "../api";
import { BarList } from "../components/charts";
import { CsvButton, Figures, Load, Notice, Page, PositionPicker, Section, SourceTag, Terms, Waiting } from "../components/ui";
import { day, downloadCsv, instrumentColor, instrumentName, rupees } from "../format";

const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);
const signed = (value?: number | null) => (value == null ? "–" : `${value > 0 ? "+" : value < 0 ? "−" : ""}${rupees(Math.abs(value))}`);

function Assumed({ source }: { source: string }) {
  return (
    <Notice tone="warn">
      {source === "synthetic" ? "Contract terms here are SYNTHETIC assumptions, not TBO terms. " : "Contract terms come from your uploaded supplier terms. "}
      See <a href={note("synthetic_assumptions.md")} target="_blank" rel="noreferrer">the written assumptions</a>.
    </Notice>
  );
}

function Options({ t }: { t: TermValue }) {
  const modelled = t.options.filter((o) => o.modelled && o.expected_profit != null);
  return (
    <>
    {modelled.length > 0 && <Section title="Expected profit by contract terms" note="Same units and price, scored on the same demand scenarios">
      <BarList format={rupees} title={(r) => String(r.label)} series={[{ key: "v", label: "Expected profit", color: "var(--series-1)" }]}
        rows={modelled.map((o, i) => ({ key: `${o.instrument}-${i}`, label: <span className="terms"><i style={{ background: instrumentColor[o.instrument] }} />{instrumentName[o.instrument]}</span>,
          sub: o.release_days_before == null ? "No release" : `Release ${o.release_days_before} days before`, badge: o.current_terms ? "Current" : undefined, values: { v: o.expected_profit ?? 0 } }))} />
    </Section>}
    <Section flush title="Contract options" aside={<div className="toolbar"><SourceTag source={t.source} /><CsvButton onClick={() => downloadCsv(`terms-${t.position_id}`,
      ["instrument", "modelled", "release_days_before", "release_by", "unit_cost", "pay_share_upfront", "expected_profit", "prob_loss", "cvar95_loss", "value_vs_current", "current_terms", "note"],
      t.options.map((o) => [o.instrument, o.modelled, o.release_days_before, o.release_by, o.unit_cost, o.pay_share_upfront, o.expected_profit, o.prob_loss, o.cvar95_loss, o.value_vs_chosen, o.current_terms, o.note ?? o.cancellation_terms]))} /></div>}
      note={`Each option at the plan's ${t.qty_per_night} units a night and ${Math.round(t.price_multiplier * 100)}% of list price, scored on the same scenarios. Current terms highlighted.`}>
      <div className="scroll"><table>
        <thead><tr><th>Terms</th><th>Release</th><th className="num">Unit cost</th><th className="num">Paid up front</th>
          <th className="num">Expected profit</th><th className="num">Chance of loss</th><th className="num">Worst 5%</th><th className="num">Against current</th></tr></thead>
        <tbody>{t.options.map((o, i) => o.modelled ? (
          <tr key={i} className={o.current_terms ? "current" : undefined}>
            <td><Terms instrument={o.instrument} />{o.current_terms && <small>Current terms</small>}</td>
            <td className="reason">{o.release_days_before == null ? "No release" : `${o.release_days_before} days before`}{o.release_by && <small>by {day(o.release_by)}</small>}<small>{o.cancellation_terms}</small></td>
            <td className="num">{o.unit_cost == null ? "–" : rupees(o.unit_cost)}</td>
            <td className="num">{percent(o.pay_share_upfront)}</td>
            <td className="num">{o.expected_profit == null ? "–" : rupees(o.expected_profit)}</td>
            <td className="num">{percent(o.prob_loss)}</td>
            <td className="num">{o.cvar95_loss == null ? "–" : rupees(o.cvar95_loss)}<small>{o.cvar95_loss != null && o.cvar95_loss < 0 ? "still a profit" : ""}</small></td>
            <td className={`num ${o.value_vs_chosen && o.value_vs_chosen > 0 ? "up" : ""}`}>{o.current_terms ? "–" : signed(o.value_vs_chosen)}</td>
          </tr>
        ) : (
          <tr key={i}><td><Terms instrument={o.instrument} /></td><td colSpan={7} className="muted">Not modelled. {o.note}</td></tr>
        ))}</tbody>
      </table></div>
    </Section>
    </>
  );
}

function Brief({ b }: { b: NegotiationBrief }) {
  if (b.summary) return <Section title="Negotiation brief"><p>{b.summary}</p></Section>;
  return (
    <Section title="Negotiation brief" note={b.instrument ? `${instrumentName[b.instrument]} terms` : undefined} aside={<SourceTag source={b.source} />}>
      <Figures items={[
        { label: "Current unit cost", value: b.current_price == null ? "–" : rupees(b.current_price), icon: "wallet" },
        { label: "Target price", icon: "target", value: b.target_price == null ? "–" : rupees(b.target_price), note: b.evidence?.target_price, tone: "good" },
        { label: "Walk-away price", icon: "x", value: b.walk_away_price == null ? "–" : rupees(b.walk_away_price), note: b.evidence?.walk_away_price, tone: "risk" },
      ]} />
      <h3>Ask for, in order of value</h3>
      <ol className="asks">{b.ask.map((a) => (
        <li key={a.ask}><b>{a.ask}</b>{a.value != null && <> · worth {signed(a.value)}</>}<small>{a.evidence}</small></li>
      ))}</ol>
      <h3>Risks</h3>
      <ul className="reasons">{b.risks.map((r) => <li key={r}>{r}</li>)}</ul>
    </Section>
  );
}

export function SupplierPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const portfolio = useApi<Portfolio>("/portfolio");
  const first = portfolio.data?.positions.find((p) => p.instrument !== "free_sale" && p.verdict === "recommend")?.id;
  const lot = id || first || "";
  const terms = useApi<TermValue>(lot ? `/positions/${lot}/terms` : null);
  const brief = useApi<NegotiationBrief>(lot ? `/positions/${lot}/negotiation` : null);
  const t = terms.data?.position_id === lot ? terms.data : undefined;
  const b = brief.data?.position_id === lot ? brief.data : undefined;
  return (
    <Page title="Supplier desk" eyebrow="Negotiate"
      lead="What each set of contract terms is worth on one position, and a brief for the supplier conversation."
      actions={lot && <Link className="button" to={`/positions/${lot}`}>Open position</Link>}>
      <PositionPicker value={lot} onChange={(next) => navigate(`/supplier/${next}`)} />
      {t && <Assumed source={t.source} />}
      {lot && <Load data={t} error={terms.error} retry={terms.reload}>{(value) => <Options t={value} />}</Load>}
      {lot && !b && !brief.error && <Waiting text="Writing the brief. The first one can take about 10 seconds…" />}
      {lot && (b || brief.error) && <Load data={b} error={brief.error} retry={brief.reload}>{(value) => <Brief b={value} />}</Load>}
    </Page>
  );
}
