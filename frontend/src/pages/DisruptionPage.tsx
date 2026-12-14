import { type FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { type Portfolio, request, type RiskEvents, type StressResult, useApi } from "../api";
import { Icon } from "../components/brand";
import { Dumbbell } from "../components/charts";
import { CsvButton, Figures, Load, Page, Section, Segments, SourceTag, Waiting } from "../components/ui";
import { rupeesShort } from "../format";
import { day, downloadCsv, rupees } from "../format";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const actionText = { release: "Release", hold: "Hold", resell: "Resell" } as const;

function Change({ before, after, money = true }: { before: number; after: number; money?: boolean }) {
  const show = money ? rupees : percent;
  const delta = after - before;
  return <>{show(after)}<small>was {show(before)}{delta !== 0 && <span className={(money ? delta > 0 : delta < 0) ? "up" : "down"}> ({delta > 0 ? "+" : "−"}{show(Math.abs(delta))})</span>}</small></>;
}

function Result({ r }: { r: StressResult }) {
  const hit = r.positions.filter((p) => p.affected);
  const [only, setOnly] = useState<"all" | "hit" | "act">("all");
  const shown = r.positions.filter((p) => only === "all" || (only === "hit" ? p.affected : p.recommended_action !== "hold"));
  const b = r.portfolio_before, a = r.portfolio_after;
  return (
    <>
      <Figures items={[
        { label: "Positions hit", value: String(hit.length), tone: "risk", note: `${rupees(r.exposed_capital)} of capital exposed` },
        { label: "Expected profit", value: rupees(a.expected_profit), note: `was ${rupees(b.expected_profit)}`, tone: a.expected_profit < b.expected_profit ? "risk" : "good" },
        { label: "Chance of a loss", value: percent(a.prob_loss), note: `was ${percent(b.prob_loss)}` },
        { label: "Worst 5% (CVaR95) change", value: `${r.cvar95_change > 0 ? "+" : ""}${rupees(r.cvar95_change)}`, note: `Average loss in the worst 5%: ${rupees(a.cvar95_loss)} (negative is a profit)`, tone: r.cvar95_change > 0 ? "risk" : undefined },
      ]} />
      <p className="muted">
        The CVaR95 figure measures the tail; it is not proof of risk control. In every market tested, the plan that maximised
        expected profit already had the best achievable worst 5%, so no risk-return trade-off was found.
      </p>
      {hit.length > 0 && <Section title="Expected profit before and after the event" note={`The ${Math.min(hit.length, 12)} affected positions with the largest change`}>
        <Dumbbell format={rupees} axisFormat={rupeesShort} beforeLabel="Before" afterLabel="After the event"
          rows={[...hit].sort((x, y) => (x.expected_profit_after - x.expected_profit_before) - (y.expected_profit_after - y.expected_profit_before)).slice(0, 12)
            .map((p) => ({ key: p.id, label: p.destination, sub: day(p.week_start), before: p.expected_profit_before, after: p.expected_profit_after }))} />
      </Section>}
      <Section flush title="Held positions under the event" note={`${r.event.destination}, ${day(r.event.starts_on)} to ${day(r.event.ends_on)}, demand × ${r.event.demand_shock}. Affected positions first.`}
        aside={<div className="toolbar"><SourceTag source={r.source} />
          <Segments label="Show" value={only} onChange={setOnly} options={[["all", "All"], ["hit", "Affected"], ["act", "Needs action"]]} /><CsvButton onClick={() => downloadCsv(`stress-${r.event.destination}-${r.event.starts_on}`,
          ["id", "destination", "week_start", "units", "affected", "expected_profit_before", "expected_profit_after", "prob_loss_before", "prob_loss_after", "action", "release_units", "release_by", "reason"],
          shown.map((p) => [p.id, p.destination, p.week_start, p.units, p.affected, p.expected_profit_before, p.expected_profit_after, p.prob_loss_before, p.prob_loss_after, p.recommended_action, p.release_units, p.release_by, p.reason]))} /></div>}>
        <div className="scroll"><table>
          <thead><tr><th>Position</th><th className="num">Units</th><th className="num">Expected profit</th><th className="num">Chance of loss</th><th>Action</th><th>Why</th></tr></thead>
          <tbody>{[...shown].sort((x, y) => Number(y.affected) - Number(x.affected)).map((p) => (
            <tr key={p.id}>
              <td><Link to={`/positions/${p.id}`}>{p.destination}</Link><small>Week of {day(p.week_start)}</small></td>
              <td className="num">{p.units}</td>
              <td className="num"><Change before={p.expected_profit_before} after={p.expected_profit_after} /></td>
              <td className="num"><Change money={false} before={p.prob_loss_before} after={p.prob_loss_after} /></td>
              <td><span className={`pill ${p.recommended_action}`}>{actionText[p.recommended_action]}</span>
                {p.release_units > 0 && <small>{p.release_units} units{p.release_by && ` by ${day(p.release_by)}`}</small>}</td>
              <td className="reason">{p.reason}</td>
            </tr>
          ))}</tbody>
        </table></div>
      </Section>
      <p className="muted">Re-scored on the same demand scenarios in {r.seconds} s.</p>
    </>
  );
}

export function DisruptionPage() {
  const portfolio = useApi<Portfolio>("/portfolio");
  const places = [...new Set(portfolio.data?.positions.map((p) => p.destination))].sort();
  const [destination, setDestination] = useState("");
  const [starts, setStarts] = useState("");
  const [ends, setEnds] = useState("");
  const [drop, setDrop] = useState("40");
  const [kind, setKind] = useState("disruption");
  const [result, setResult] = useState<StressResult>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const place = destination || places[0] || "";
  const library = useApi<RiskEvents>("/risk-events").data;

  /** Fill the form from a past event, starting on the first held week at that destination. */
  function applyPreset(id: string) {
    const preset = library?.events.find((e) => e.event_id === id)?.preset;
    if (!preset) return;
    const first = portfolio.data?.positions.filter((p) => p.destination === preset.destination).map((p) => p.travel_start).sort()[0];
    const start = starts || first || portfolio.data?.as_of || "";
    setDestination(preset.destination);
    // A festival raises demand, so the drop is negative.
    setDrop(String(Math.round((1 - preset.demand_shock) * 100)));
    setKind(preset.kind);
    if (start) {
      const end = new Date(`${start}T00:00:00Z`);
      end.setUTCDate(end.getUTCDate() + preset.days - 1);
      setStarts(start);
      setEnds(end.toISOString().slice(0, 10));
    }
  }

  async function run(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(undefined); setResult(undefined);
    try {
      setResult(await request<StressResult>("/stress", {
        destination: place, starts_on: starts, ends_on: ends, demand_shock: 1 - Number(drop) / 100, kind,
      }));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Page title="Disruption desk"
      lead="Describe an event that cuts demand. Every held position is re-scored and given an action: release units while you still can, hold, or resell.">
      <Section title="Describe the event" note="Pick where and when demand drops, and by how much.">
        {library?.note && <p className="muted">{library.note}</p>}
        {!!library?.events.length && <label className="picker">Start from the event library
          <select value="" onChange={(e) => applyPreset(e.target.value)}>
            <option value="">Choose…</option>
            {library.events.map((e) => <option key={e.event_id} value={e.event_id}>
              {e.name} · {e.destination} · {day(e.starts_on)} · demand {e.demand_change > 0 ? "+" : ""}{Math.round(e.demand_change * 100)}%</option>)}
          </select></label>}
        <form className="fields" onSubmit={run}>
          <label>Destination<select value={place} onChange={(e) => setDestination(e.target.value)} required>
            {places.map((d) => <option key={d}>{d}</option>)}</select></label>
          <label>First night<input type="date" required value={starts} onChange={(e) => setStarts(e.target.value)} /></label>
          <label>Last night<input type="date" required min={starts} value={ends} onChange={(e) => setEnds(e.target.value)} /></label>
          <label>Demand drop (%)<input type="number" min={-200} max={100} step={1} required value={drop} onChange={(e) => setDrop(e.target.value)} /></label>
          <label>Kind<select value={kind} onChange={(e) => setKind(e.target.value)}>
            {["disruption", "festival", "weather", "strike", "health", "political"].map((k) => <option key={k}>{k}</option>)}</select></label>
          <button className="button primary" disabled={busy || !place}>{busy ? "Re-scoring…" : <><Icon name="disruption" size={15} />Stress the portfolio</>}</button>
        </form>
        <p className="muted" style={{ marginTop: 12 }}>A {drop || 0}% drop (negative means a rise) multiplies demand on the affected nights by {(1 - Number(drop || 0) / 100).toFixed(2)}.</p>
      </Section>
      {busy && <Waiting text="Re-scoring held positions on the demand scenarios…" />}
      {(result || error) && <Load data={result} error={error}>{(r) => <Result r={r} />}</Load>}
    </Page>
  );
}
