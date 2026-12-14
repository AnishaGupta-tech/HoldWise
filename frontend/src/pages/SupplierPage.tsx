import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { type Instrument, type NegotiationBrief, type OfferComparison, type OfferEvaluation, type OfferRequest, type Portfolio, request, type TermValue, useApi } from "../api";
import { CsvButton, Figures, Load, Notice, Page, PositionPicker, Section, SourceTag, Tabs, Terms, Waiting } from "../components/ui";
import { day, downloadCsv, instrumentColor, instrumentName, rupees } from "../format";

const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);
const signed = (value?: number | null) => (value == null ? "–" : `${value > 0 ? "+" : value < 0 ? "−" : ""}${rupees(Math.abs(value))}`);

function Options({ t }: { t: TermValue }) {
  const modelled = t.options.filter((o) => o.modelled && o.expected_profit != null)
    .sort((a, b) => (b.expected_profit ?? 0) - (a.expected_profit ?? 0));
  const skipped = t.options.filter((o) => !o.modelled);
  const best = modelled[0];
  const top = Math.max(...modelled.map((o) => Math.abs(o.expected_profit ?? 0)), 1);
  return (
    <>
      {best && (
        <section className="answer">
          <div>
            <small>At {t.qty_per_night} units a night, {Math.round(t.price_multiplier * 100)}% of list price</small>
            <h2>{best.current_terms ? "Your current terms earn the most" : `${instrumentName[best.instrument]}${best.release_days_before == null ? "" : `, release ${best.release_days_before} days before,`} earns ${rupees(best.value_vs_chosen ?? 0)} more`}</h2>
            <p>{best.current_terms ? "No other option below beats them." : `${best.release_days_before == null ? "No release date." : `Unsold units can be returned up to ${best.release_days_before} days before travel.`} Compare the options before you ask for it.`}</p>
          </div>
          <div className="toolbar"><SourceTag source={t.source} /><CsvButton onClick={() => downloadCsv(`terms-${t.position_id}`,
            ["instrument", "modelled", "release_days_before", "release_by", "unit_cost", "pay_share_upfront", "expected_profit", "prob_loss", "cvar95_loss", "value_vs_current", "current_terms", "note"],
            t.options.map((o) => [o.instrument, o.modelled, o.release_days_before, o.release_by, o.unit_cost, o.pay_share_upfront, o.expected_profit, o.prob_loss, o.cvar95_loss, o.value_vs_chosen, o.current_terms, o.note ?? o.cancellation_terms]))} /></div>
        </section>
      )}
      <div className="options">
        {modelled.map((o, i) => (
          <article key={`${o.instrument}-${i}`} className={o.current_terms ? "option current-option" : "option"}>
            <header>
              <Terms instrument={o.instrument} />
              {o.current_terms ? <span className="pill plain-dot">Current</span> : i === 0 && <span className="pill good plain-dot">Highest profit</span>}
            </header>
            <p className="option-release">{o.release_days_before == null ? "No release" : `Release ${o.release_days_before} days before`}{o.release_by && `, by ${day(o.release_by)}`}</p>
            <div className="option-profit">
              <b>{rupees(o.expected_profit ?? 0)}</b>
              <small className={o.value_vs_chosen && o.value_vs_chosen > 0 ? "up" : undefined}>{o.current_terms ? "expected profit" : `${signed(o.value_vs_chosen)} against current`}</small>
              <div className="track"><i style={{ width: `${(Math.abs(o.expected_profit ?? 0) / top) * 100}%`, background: instrumentColor[o.instrument] }} /></div>
            </div>
            <dl>
              <div><dt>Unit cost</dt><dd>{o.unit_cost == null ? "–" : rupees(o.unit_cost)}</dd></div>
              <div><dt>Paid up front</dt><dd>{percent(o.pay_share_upfront)}</dd></div>
              <div><dt>Chance of loss</dt><dd>{percent(o.prob_loss)}</dd></div>
              <div><dt>Bad case (worst 5%)</dt><dd>{o.cvar95_loss == null ? "–" : o.cvar95_loss < 0 ? `${rupees(-o.cvar95_loss)} profit` : `${rupees(o.cvar95_loss)} loss`}</dd></div>
            </dl>
            <p className="option-note">{o.cancellation_terms}</p>
          </article>
        ))}
      </div>
      {skipped.length > 0 && <Section title="Not compared here">
        <ul className="reasons">{skipped.map((o, i) => <li key={i}><b>{instrumentName[o.instrument]}:</b> {(o.note ?? "").replace(/^not modelled:\s*/i, "")}</li>)}</ul>
      </Section>}
    </>
  );
}

function Brief({ b }: { b: NegotiationBrief }) {
  if (b.summary) return <Section title="Negotiation brief"><p>{b.summary}</p></Section>;
  const price = (v?: number | null) => (v == null ? "–" : rupees(v));
  return (
    <>
      <div className="steps prices">
        <article><h3>Paying now</h3><b>{price(b.current_price)}</b><p>Unit cost on {b.instrument ? instrumentName[b.instrument].toLowerCase() : "current"} terms</p></article>
        <article className="target"><h3>Aim for</h3><b>{price(b.target_price)}</b><p>{b.evidence?.target_price}</p></article>
        <article className="walk"><h3>Walk away above</h3><b>{price(b.walk_away_price)}</b><p>{b.evidence?.walk_away_price}</p></article>
      </div>
      <div className="grid-3-1">
        <Section title="What to ask for" note="Most valuable first" aside={<SourceTag source={b.source} />}>
          <ol className="asks">{b.ask.map((a) => (
            <li key={a.ask}><b>{a.ask}</b>{a.value != null && <span className="pill good plain-dot">worth {signed(a.value)}</span>}<small>{a.evidence}</small></li>
          ))}</ol>
        </Section>
        <Section title="Risks to keep in mind">
          <ul className="reasons">{b.risks.map((r) => <li key={r}>{r}</li>)}</ul>
        </Section>
      </div>
    </>
  );
}

const offerKinds: Record<"hotel" | "air", Instrument[]> = {
  hotel: ["releasable_allotment", "guaranteed_block"],
  air: ["air_series", "guaranteed_block"],
};

function Verdict({ r }: { r: OfferEvaluation }) {
  const i = r.plan_impact!;
  const take = r.verdict === "take";
  const unit = (v?: number | null) => (v == null ? "–" : rupees(v));
  return (
    <>
      <Notice tone={take ? "good" : "warn"} role="status">
        <b>{take ? "Take it" : "Decline"}.</b> {take
          ? `Worth ${signed(r.value_vs_free_sale)} more than selling the same units on free sale.`
          : `Worth ${signed(r.value_vs_free_sale)} against free sale: waiting is better at this price.`}
        {r.target_unit_cost != null && <> Aim for {rupees(r.target_unit_cost)} a unit, where even the worst 5% breaks even.</>}
        {r.walk_away_unit_cost != null && <> Walk away above {rupees(r.walk_away_unit_cost)} a unit (the offer is {rupees(r.unit_cost ?? 0)}).</>}
      </Notice>
      <Figures items={[
        { label: "Expected profit", value: unit(r.expected_profit), note: `Median ${unit(r.profit_p50)} · chance of a loss ${percent(r.prob_loss)}`, tone: "good" },
        { label: "Worst 5% (CVaR95)", value: unit(r.cvar95_loss), note: r.cvar95_loss != null && r.cvar95_loss < 0 ? "Negative is a profit even then" : "Average loss in the worst 5%" },
        { label: "Paid up front", value: unit(r.capital), note: `${percent(r.pay_share_upfront)} of ${r.units} units` },
        { label: "Release by", value: r.release_by ? day(r.release_by) : "No release", note: r.release_days_before != null ? `${r.release_days_before} days before travel` : "Every unit is paid" },
      ]} />
      <Section flush title="Effect on the plan" note={i.replaces ? `Replaces the current ${instrumentName[i.replaces]} contract on this lot` : "Added to the plan; this lot has no contract today"}>
        <table className="plain"><thead><tr><th /><th className="num">Before</th><th className="num">After</th><th className="num">Change</th></tr></thead><tbody>
          <tr><td>Capital committed</td><td className="num">{rupees(i.capital_before)}</td><td className="num">{rupees(i.capital_after)}</td><td className="num">{signed(i.capital_after - i.capital_before)}</td></tr>
          <tr><td>Expected profit</td><td className="num">{rupees(i.expected_profit_before)}</td><td className="num">{rupees(i.expected_profit_after)}</td><td className="num">{signed(i.expected_profit_after - i.expected_profit_before)}</td></tr>
          <tr><td>Worst 5% (CVaR95)</td><td className="num">{rupees(i.cvar95_loss_before)}</td><td className="num">{rupees(i.cvar95_loss_after)}</td><td className="num">{signed(i.cvar95_change)}</td></tr>
        </tbody></table>
        <p className="muted pad">
          {i.within_budget ? `Within the ${rupees(i.budget)} budget.` : `Over the ${rupees(i.budget)} budget.`}{" "}
          {i.within_risk_limit ? `Within the ${rupees(i.risk_limit)} tail-loss limit.` : `Breaks the ${rupees(i.risk_limit)} tail-loss limit.`}{" "}
          Scored on {r.scenarios} demand scenarios. This is a screening limit, not proof of risk control.
        </p>
      </Section>
    </>
  );
}

function OfferDesk({ portfolio, lot }: { portfolio: Portfolio; lot: string }) {
  const p = portfolio.positions.find((x) => x.id === lot);
  const [form, setForm] = useState<Record<string, string>>({});
  const [result, setResult] = useState<OfferEvaluation>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [basket, setBasket] = useState<OfferRequest[]>([]);
  const [comparison, setComparison] = useState<OfferComparison>();
  if (!p) return null;
  const product = p.product;
  const value = (k: string, fallback: string) => form[k] ?? fallback;
  const set = (k: string) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  function offer(productKey = p!.product_key): OfferRequest {
    return {
      week_start: value("week", p!.week_start ?? p!.travel_start),
      instrument: value("instrument", p!.instrument) as Instrument,
      qty_per_night: Number(value("qty", String(Math.max(1, Math.round(p!.units / 7))))),
      unit_cost: Number(value("cost", String(p!.unit_cost))),
      price_multiplier: Number(value("price", "100")) / 100,
      ...(productKey ? { product_key: productKey } : { destination: p!.destination, product_type: product }),
      ...(value("days", "") !== "" ? { release_days_before: Number(value("days", "")) } : {}),
      ...(value("upfront", "") !== "" ? { pay_share_upfront: Number(value("upfront", "")) / 100 } : {}),
    };
  }

  async function compare() {
    setBusy(true); setError(undefined); setComparison(undefined);
    try {
      setComparison(await request<OfferComparison>("/offers/compare", { offers: basket }));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function run(event?: FormEvent, productKey?: string) {
    event?.preventDefault();
    setBusy(true); setError(undefined); setResult(undefined);
    const body = offer(productKey);
    try {
      setResult(await request<OfferEvaluation>("/offers/evaluate", body));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Section title="Evaluate a supplier offer" note="A supplier offers units at a price on terms. Is it better than free sale, and what does it do to the plan? Starts from this position; change anything the supplier changed.">
        <form className="offer-form" onSubmit={run}>
          <fieldset><legend>What they offer</legend><div className="fields">
          <label>Week (any date in it)<input type="date" required value={value("week", p.week_start ?? p.travel_start)} onChange={set("week")} /></label>
          <label>Contract<select value={value("instrument", p.instrument)} onChange={set("instrument")}>
            {offerKinds[product].map((k) => <option key={k} value={k}>{instrumentName[k]}</option>)}</select></label>
          <label>Units per night<input type="number" min={1} required value={value("qty", String(Math.max(1, Math.round(p.units / 7))))} onChange={set("qty")} /></label>
          <label>Unit cost (₹)<input type="number" min={0} step="any" required value={value("cost", String(p.unit_cost))} onChange={set("cost")} /></label>
          </div></fieldset>
          <fieldset><legend>Conditions</legend><div className="fields">
          <label>Release days before<input type="number" min={0} placeholder="current terms" value={value("days", "")} onChange={set("days")} /></label>
          <label>Paid up front (%)<input type="number" min={0} max={100} placeholder="current terms" value={value("upfront", "")} onChange={set("upfront")} /></label>
          <label>Selling price (% of list)<input type="number" min={1} max={500} required value={value("price", "100")} onChange={set("price")} /></label>
          </div></fieldset>
          <div className="offer-actions">
          <button className="button primary" disabled={busy}>{busy ? "Scoring…" : "Score the offer"}</button>
          <button type="button" className="button" disabled={busy || basket.length >= 12}
            onClick={() => { setBasket([...basket, offer()]); setComparison(undefined); }}>Add to comparison</button>
          </div>
        </form>
      </Section>
      {busy && <Waiting text="Scoring the offer on the demand scenarios…" />}
      {error && <Notice tone="bad" role="alert">{error}</Notice>}
      {result?.error && (
        <Notice tone="warn" role="alert">
          {result.error}.
          {result.product_keys.length > 0 && <> Choose the product: {result.product_keys.map((k) => <button key={k} type="button" className="button small" onClick={() => run(undefined, k)}>{k}</button>)}</>}
          {result.weeks.length > 0 && <> Planned weeks: {result.weeks.map((w) => day(w)).join(", ")}.</>}
          {result.instruments.length > 0 && <> Modelled here: {result.instruments.map((k) => instrumentName[k]).join(", ")}.</>}
        </Notice>
      )}
      {result && !result.error && result.plan_impact && <Verdict r={result} />}
      {basket.length > 0 && (
        <Section flush title={`Compare offers (${basket.length} of 12)`} note="Picks the set that earns most within the budget and tail-loss limit, with at most one contract per lot."
          aside={<div className="toolbar">{comparison && <SourceTag source={comparison.source} />}
            <button type="button" className="button small" onClick={() => { setBasket([]); setComparison(undefined); }}>Clear</button>
            <button type="button" className="button small primary" disabled={busy} onClick={compare}>Choose the best set</button></div>}>
          <div className="scroll"><table>
            <thead><tr><th>Offer</th><th className="num">Units a night</th><th className="num">Unit cost</th><th className="num">Expected profit</th><th>Choice</th></tr></thead>
            <tbody>{basket.map((o, n) => {
              const scored = comparison?.offers.find((x) => x.index === n);
              return (
                <tr key={n} className={scored?.chosen ? "current" : undefined}>
                  <td><Terms instrument={o.instrument} /><small>{o.product_key ?? o.destination} · week of {day(o.week_start)}</small></td>
                  <td className="num">{o.qty_per_night}</td>
                  <td className="num">{rupees(o.unit_cost)}</td>
                  <td className="num">{scored?.expected_profit == null ? "–" : rupees(scored.expected_profit)}</td>
                  <td>{!scored ? "–" : scored.error ? <span className="muted">{scored.error}</span> : scored.chosen ? "Take" : "Leave"}</td>
                </tr>
              );
            })}</tbody>
          </table></div>
          {comparison?.error && <p className="muted pad">{comparison.error}</p>}
          {comparison?.before && comparison.after && <p className="muted pad">
            Plan expected profit {rupees(comparison.before.expected_profit)} → {rupees(comparison.after.expected_profit)}; capital {rupees(comparison.before.capital)} → {rupees(comparison.after.capital)} (budget {rupees(comparison.budget ?? 0)}).
          </p>}
        </Section>
      )}
    </>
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
    <Page title="Supplier desk"
      lead="Pick a position, compare contract terms, test a supplier's offer, then take the brief into the conversation."
      actions={lot && <Link className="button" to={`/positions/${lot}`}>Open position</Link>}>
      <PositionPicker value={lot} onChange={(next) => navigate(`/supplier/${next}`)} />
      {t && (
        <dl className="summary-strip">
          <div><dt>Current terms</dt><dd>{t.chosen.instrument ? instrumentName[t.chosen.instrument] : "No contract"}</dd></div>
          <div><dt>Release</dt><dd>{t.chosen.release_days_before == null ? "No release" : `${t.chosen.release_days_before} days before`}</dd></div>
          <div><dt>Week of</dt><dd>{day(t.week_start)}</dd></div>
          <div><dt>Units a night</dt><dd>{t.qty_per_night}</dd></div>
          <div><dt>Selling price</dt><dd>{Math.round(t.price_multiplier * 100)}% of list</dd></div>
          <div><dt>Terms used</dt><dd>{t.source === "synthetic" ? "Planning assumptions" : "Your supplier terms"}</dd></div>
        </dl>
      )}
      {lot && <Tabs label="Supplier desk" tabs={[
        { key: "terms", label: "1. Compare terms", content: <Load data={t} error={terms.error} retry={terms.reload}>{(value) => <Options t={value} />}</Load> },
        { key: "offer", label: "2. Test an offer", content: portfolio.data ? <OfferDesk key={lot} portfolio={portfolio.data} lot={lot} /> : <Waiting text="Loading the position…" /> },
        { key: "brief", label: "3. Negotiation brief", content: b || brief.error
          ? <Load data={b} error={brief.error} retry={brief.reload}>{(value) => <Brief b={value} />}</Load>
          : <Waiting text="Writing the brief. The first one can take about 10 seconds…" /> },
      ]} />}
    </Page>
  );
}
