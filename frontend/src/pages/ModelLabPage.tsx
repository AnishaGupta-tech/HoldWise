import { useState } from "react";
import { type ModelLab, type TaskReport, useApi } from "../api";
import { BarList } from "../components/charts";
import { PledgesCard, TrackRecordCard } from "../components/evidence";
import { Figures, Load, Notice, Page, Section, SourceTag, Tabs } from "../components/ui";

type Score = TaskReport["models"][number];

/** Candidates are lettered in listed order; their internal names stay off the screen. */
const label = (task: TaskReport, name: string) => {
  const i = task.models.findIndex((m) => m.name === name);
  return i < 0 ? "Earlier approach" : `Approach ${String.fromCharCode(65 + i)}`;
};
const number = (value: number) =>
  Math.abs(value) >= 1e6 ? `${(value / 1e6).toFixed(1)}m` : Math.abs(value) >= 100 ? value.toFixed(0) : value.toPrecision(3);
const offTarget = (m: Score) => m.coverage_p10_p90 != null && (m.coverage_p10_p90 < 0.75 || m.coverage_p10_p90 > 0.85);
const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);

function Bars({ task }: { task: TaskReport }) {
  const ordered = [...task.models].sort((a, b) => (task.higher_is_better ? b.mean - a.mean : a.mean - b.mean));
  return (
    <BarList format={number} title={(r) => String(r.label)}
      series={[{ key: "v", label: task.deciding_metric, color: "var(--series-1)" }]}
      rows={ordered.map((m) => ({ key: m.name, label: label(task, m.name), badge: m.chosen ? "Chosen" : undefined, sub: m.eligible === false ? "Not eligible" : undefined, values: { v: m.mean } }))} />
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
        { label: task.champion ? "Champion (in use)" : "Chosen approach", value: label(task, task.chosen), note: task.champion ? `Score ${number(task.champion.mean)}${task.champion.since_fingerprint ? ` since data ${task.champion.since_fingerprint.slice(0, 8)}` : ""}` : undefined },
        { label: "Rule choice this run", value: label(task, task.rule_choice ?? task.chosen), note: task.best === task.rule_choice ? "Best eligible candidate" : `Best eligible: ${label(task, task.best)}. A simpler one was close enough` },
        { label: "Data", value: task.synthetic ? "Modelled" : "Real", tone: task.synthetic ? undefined : "good", note: `${task.dataset ? `${task.dataset.replace(/_/g, " ")} · ` : ""}${task.units_scored ?? "?"} units scored` },
        ...(bands ? [{ label: "10–90% band hit rate", value: percent(picked?.coverage_p10_p90), note: "A calibrated band is about 80%" }] : []),
      ]} />
      {task.cautions.map((c) => <Notice tone="warn" key={c}>{c}</Notice>)}
      <Section title="Candidates compared" note={`${task.deciding_metric}. ${task.higher_is_better ? "Higher is better." : "Lower is better."}`}>
        <Bars task={task} />
      </Section>
      <Section flush title="Scores" note="Each candidate against the best eligible one, with a bootstrap check on whether the gap is real. A range forecast whose 10–90% band misses 75–85% cannot win.">
        <div className="scroll"><table>
          <thead><tr><th>Approach</th><th className="num">Score</th><th className="num">Against best</th>
            {bands && <th className="num">Band hit rate</th>}</tr></thead>
          <tbody>{task.models.map((m) => (
            <tr key={m.name}><td>{label(task, m.name)}{m.chosen && <small>{task.champion ? "Champion" : "Chosen"}</small>}{m.eligible === false && <small className="bad">not eligible</small>}</td>
              <td className="num">{number(m.mean)}</td><td className="num"><Verdict m={m} /></td>
              {bands && <td className="num">{percent(m.coverage_p10_p90)}{offTarget(m) && <small className="bad">outside 75–85%, cannot win</small>}</td>}</tr>
          ))}</tbody>
        </table></div>
      </Section>
    </>
  );
}

export function ModelLabPage() {
  const { data, error, reload } = useApi<ModelLab>("/models");
  const [selected, setSelected] = useState<string>();
  return (
    <Page title="Model lab"
      lead="Every forecast is compared with simpler alternatives under a rule fixed before the results. The rule picks one each run; it replaces the champion in use only when it is significantly better.">
      <Load data={data} error={error} retry={reload}>
        {(lab) => {
          const id = (t: TaskReport) => t.key ?? t.task;
          const task = lab.tasks.find((t) => id(t) === selected) ?? lab.tasks[0];
          return (
            <Tabs label="Model lab" tabs={[
              { key: "models", label: "Comparisons", count: lab.tasks.length, content: <>
                <div className="lab">
                  <nav aria-label="Tasks" className="lab-list">
                    {(["real data", "synthetic"] as const).map((group) => (
                      <div key={group}>
                        <span className="nav-label"><SourceTag source={group} /> {group === "synthetic" ? "Modelled market" : "Public real-world data"}</span>
                        {lab.tasks.filter((t) => t.source === group).map((t) => (
                          <button key={id(t)} type="button" aria-pressed={id(t) === id(task)} onClick={() => setSelected(id(t))}>
                            {t.title}<small>{label(t, t.chosen)}</small>
                          </button>
                        ))}
                      </div>
                    ))}
                  </nav>
                  <div className="lab-detail"><h2 className="lab-title">{task.title} <SourceTag source={task.source} /></h2><Detail task={task} /></div>
                </div>
              </> },
              { key: "record", label: "Track record", content: <TrackRecordCard /> },
              { key: "ideas", label: "Tested ideas", content: <PledgesCard /> },
              { key: "rule", label: "Choice rule", content: <Section title="Choice rule" note="Written once, applied to every task"><p className="rule">{lab.rule}</p></Section> },
            ]} />
          );
        }}
      </Load>
    </Page>
  );
}
