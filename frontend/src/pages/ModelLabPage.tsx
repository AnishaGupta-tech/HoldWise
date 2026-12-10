import { useState } from "react";
import { type ModelLab, type TaskReport, useApi } from "../api";
import { BarList } from "../components/charts";
import { PledgesCard, TrackRecordCard } from "../components/evidence";
import { Figures, Load, Notice, Page, Section, SourceTag } from "../components/ui";

type Score = TaskReport["models"][number];

const label = (name: string) => name.replace(/_/g, " ");
const number = (value: number) =>
  Math.abs(value) >= 1e6 ? `${(value / 1e6).toFixed(1)}m` : Math.abs(value) >= 100 ? value.toFixed(0) : value.toPrecision(3);
const offTarget = (m: Score) => m.coverage_p10_p90 != null && (m.coverage_p10_p90 < 0.75 || m.coverage_p10_p90 > 0.85);
const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);

function Bars({ task }: { task: TaskReport }) {
  const ordered = [...task.models].sort((a, b) => (task.higher_is_better ? b.mean - a.mean : a.mean - b.mean));
  return (
    <BarList format={number} title={(r) => String(r.label)}
      series={[{ key: "v", label: task.deciding_metric, color: "var(--series-1)" }]}
      rows={ordered.map((m) => ({ key: m.name, label: label(m.name), badge: m.chosen ? "Chosen" : undefined, sub: m.eligible === false ? "Not eligible" : undefined, values: { v: m.mean } }))} />
  );
}

function Verdict({ m }: { m: Score }) {
  if (m.best) return <span className="good-text">Best eligible</span>;
  return <>{m.gap_vs_best_pct == null ? "–" : ((g) => `${g > 0 ? "+" : ""}${g}%`)(Math.round(m.gap_vs_best_pct * 100) || 0)}{m.significantly_worse && <small>significantly worse</small>}</>;
}

function Detail({ task }: { task: TaskReport }) {
  const picked = task.models.find((m) => m.chosen);
  const bands = task.models.some((m) => m.coverage_p10_p90 != null);
  return (
    <>
      <Figures items={[
        { label: task.champion ? "Champion (in use)" : "Chosen model", value: label(task.chosen), icon: "models", tone: "accent", note: task.champion ? `Score ${number(task.champion.mean)}${task.champion.since_fingerprint ? ` since data ${task.champion.since_fingerprint.slice(0, 8)}` : ""}` : undefined },
        { label: "Rule choice this run", value: label(task.rule_choice ?? task.chosen), icon: "target", note: task.best === task.rule_choice ? "Best eligible candidate" : `Best eligible: ${label(task.best)}. A simpler model was close enough` },
        { label: "Data", value: task.synthetic ? "Simulated" : "Real", icon: "data", tone: task.synthetic ? undefined : "good", note: `${task.dataset ? `${task.dataset.replace(/_/g, " ")} · ` : ""}${task.units_scored ?? "?"} units scored` },
        ...(bands ? [{ label: "10–90% band hit rate", value: percent(picked?.coverage_p10_p90), icon: "check" as const, note: "A calibrated band is about 80%" }] : []),
      ]} />
      {(task.promotion || task.coverage_guard) && (
        <Section title="Champion and challenger">
          <table className="plain"><tbody>
            {task.promotion && <tr><td>Promotion</td><td>{task.promotion}</td></tr>}
            {task.previous_champion && <tr><td>Previous champion</td><td>{label(task.previous_champion.model)} ({number(task.previous_champion.mean)})</td></tr>}
            {task.coverage_guard && <tr><td>Coverage guard</td><td>{task.coverage_guard}{task.coverage_target && ` (target ${percent(task.coverage_target[0])}–${percent(task.coverage_target[1])})`}</td></tr>}
          </tbody></table>
        </Section>
      )}
      {task.cautions.map((c) => <Notice tone="warn" key={c}>{c}</Notice>)}
      <Section title="Candidates compared" note={`${task.deciding_metric}. ${task.higher_is_better ? "Higher is better." : "Lower is better."}`}>
        <Bars task={task} />
      </Section>
      <Section flush title="Scores" note="Each candidate against the best eligible one, with a bootstrap check on whether the gap is real. A range forecast whose 10–90% band misses 75–85% cannot win.">
        <div className="scroll"><table>
          <thead><tr><th>Model</th><th className="num">Score</th><th className="num">Against best</th>
            {bands && <th className="num">Band hit rate</th>}</tr></thead>
          <tbody>{task.models.map((m) => (
            <tr key={m.name}><td>{label(m.name)}{m.chosen && <small>{task.champion ? "Champion" : "Chosen"}</small>}{m.eligible === false && <small className="bad">not eligible</small>}</td>
              <td className="num">{number(m.mean)}</td><td className="num"><Verdict m={m} /></td>
              {bands && <td className="num">{percent(m.coverage_p10_p90)}{offTarget(m) && <small className="bad">outside 75–85%, cannot win</small>}</td>}</tr>
          ))}</tbody>
        </table></div>
      </Section>
      <Section title="Why this model, and where it stops">
        <p>{task.reason}</p>
        {task.limits.length > 0 && <ul className="reasons">{task.limits.map((l) => <li key={l}>{l}</li>)}</ul>}
      </Section>
    </>
  );
}

export function ModelLabPage() {
  const { data, error, reload } = useApi<ModelLab>("/models");
  const [selected, setSelected] = useState<string>();
  return (
    <Page title="Model lab" eyebrow="Evidence"
      lead="Every model is compared with simpler alternatives under a rule fixed before the results. The rule picks a model each run; it replaces the champion in use only when it is significantly better.">
      <Load data={data} error={error} retry={reload}>
        {(lab) => {
          const id = (t: TaskReport) => t.key ?? t.task;
          const task = lab.tasks.find((t) => id(t) === selected) ?? lab.tasks[0];
          return (
            <>
              <div className="lab">
                <nav aria-label="Tasks" className="lab-list">
                  {(["real data", "synthetic"] as const).map((group) => (
                    <div key={group}>
                      <span className="nav-label"><SourceTag source={group} /> {group === "synthetic" ? "Simulated market" : "Public real-world data"}</span>
                      {lab.tasks.filter((t) => t.source === group).map((t) => (
                        <button key={id(t)} type="button" aria-pressed={id(t) === id(task)} onClick={() => setSelected(id(t))}>
                          {t.title}<small>{label(t.chosen)}</small>
                        </button>
                      ))}
                    </div>
                  ))}
                </nav>
                <div className="lab-detail"><h2 className="lab-title">{task.title} <SourceTag source={task.source} /></h2><Detail task={task} /></div>
              </div>
              <Section title="Choice rule" note="Written once, applied to every task"><p className="rule">{lab.rule}</p></Section>
              <TrackRecordCard />
              <PledgesCard />
            </>
          );
        }}
      </Load>
    </Page>
  );
}
