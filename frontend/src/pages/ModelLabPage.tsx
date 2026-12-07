import { useState } from "react";
import { type ModelLab, type TaskReport, useApi } from "../api";
import { Figures, Load, Page, Section } from "../components/ui";

type Score = TaskReport["models"][number];

const label = (name: string) => name.replace(/_/g, " ");
const number = (value: number) =>
  Math.abs(value) >= 1e6 ? `${(value / 1e6).toFixed(1)}m` : Math.abs(value) >= 100 ? value.toFixed(0) : value.toPrecision(3);
const offTarget = (m: Score) => m.coverage_p10_p90 != null && (m.coverage_p10_p90 < 0.75 || m.coverage_p10_p90 > 0.85);
const percent = (value?: number | null) => (value == null ? "–" : `${Math.round(value * 100)}%`);

function Bars({ task }: { task: TaskReport }) {
  const worst = Math.max(...task.models.map((m) => Math.abs(m.mean)));
  const ordered = [...task.models].sort((a, b) => (task.higher_is_better ? b.mean - a.mean : a.mean - b.mean));
  return (
    <ul className="bars">
      {ordered.map((m) => (
        <li key={m.name}>
          <b>{label(m.name)}{m.chosen && <small className="pick"> Chosen</small>}</b>
          <span>
            <i style={{ width: `${(Math.abs(m.mean) / worst) * 100}%`, background: m.chosen ? "var(--series-1)" : "#b9c3d0" }} />
            <em>{number(m.mean)}</em>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Verdict({ m }: { m: Score }) {
  if (m.best) return <span className="good-text">Best eligible</span>;
  return <>{m.gap_vs_best_pct == null ? "–" : ((g) => `${g > 0 ? "+" : ""}${g}%`)(Math.round(m.gap_vs_best_pct * 100) || 0)}{m.significantly_worse && <small>significantly worse</small>}</>;
}

function Detail({ task }: { task: TaskReport }) {
  const picked = task.models.find((m) => m.chosen)!;
  const bands = task.models.some((m) => m.coverage_p10_p90 != null);
  return (
    <>
      <Figures items={[
        { label: "Chosen model", value: label(task.chosen), note: task.best === task.chosen ? "Best eligible candidate" : `Best eligible: ${label(task.best)}. A simpler model was close enough` },
        { label: "Data", value: task.synthetic ? "Simulated" : "Real", tone: task.synthetic ? undefined : "good", note: `${task.units_scored ?? "?"} units scored` },
        ...(bands ? [{ label: "10–90% band hit rate", value: percent(picked.coverage_p10_p90), note: "A calibrated band is about 80%" }] : []),
      ]} />
      {task.cautions.map((c) => <div className="notice" role="note" key={c}>{c}</div>)}
      <Section title="Candidates compared" note={`${task.deciding_metric}. ${task.higher_is_better ? "Higher is better." : "Lower is better."}`}>
        <Bars task={task} />
      </Section>
      <Section flush title="Scores" note="Each candidate against the best eligible one, with a bootstrap check on whether the gap is real. A range forecast whose 10–90% band misses 75–85% cannot win.">
        <div className="scroll"><table>
          <thead><tr><th>Model</th><th className="num">Score</th><th className="num">Against best</th>
            {bands && <th className="num">Band hit rate</th>}</tr></thead>
          <tbody>{task.models.map((m) => (
            <tr key={m.name}><td>{label(m.name)}{m.chosen && <small>Chosen</small>}</td>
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
      lead="Every model is compared with simpler alternatives under a rule fixed before the results. The lowest score wins unless a simpler model is close enough.">
      <Load data={data} error={error} retry={reload}>
        {(lab) => {
          const task = lab.tasks.find((t) => t.task === selected) ?? lab.tasks[0];
          return (
            <>
              <div className="lab">
                <nav aria-label="Tasks" className="lab-list">
                  {(["Real data", "Simulated market"] as const).map((group) => (
                    <div key={group}>
                      <span className="group">{group}</span>
                      {lab.tasks.filter((t) => t.synthetic === (group === "Simulated market")).map((t) => (
                        <button key={t.task} type="button" aria-pressed={t.task === task.task} onClick={() => setSelected(t.task)}>
                          {t.title}<small>{label(t.chosen)}</small>
                        </button>
                      ))}
                    </div>
                  ))}
                </nav>
                <div className="lab-detail"><h2 className="lab-title">{task.title}</h2><Detail task={task} /></div>
              </div>
              <Section title="Choice rule" note="Written once, applied to every task"><p className="rule">{lab.rule}</p></Section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
