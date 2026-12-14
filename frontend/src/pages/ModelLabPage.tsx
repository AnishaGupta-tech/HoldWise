import { useState } from "react";
import { type ModelLab, type TaskReport, useApi } from "../api";
import { Icon } from "../components/brand";
import { PledgesCard, TrackRecordCard } from "../components/evidence";
import { Load, Notice, Page, Section, SourceTag, Tabs } from "../components/ui";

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

/** The gap to the best eligible candidate, in words. */
function gap(m: Score) {
  if (m.best) return "Best eligible score";
  if (m.gap_vs_best_pct == null) return "–";
  const value = Math.round(m.gap_vs_best_pct * 100) || 0;
  if (value === 0) return "Level with the best";
  return `${Math.abs(value)}% ${value > 0 ? "above" : "below"} the best${m.significantly_worse ? ", a real gap" : ""}`;
}

function Ranking({ task }: { task: TaskReport }) {
  const ordered = [...task.models].sort((a, b) => (task.higher_is_better ? b.mean - a.mean : a.mean - b.mean));
  const top = Math.max(...task.models.map((m) => Math.abs(m.mean)), 1e-9);
  const bands = task.models.some((m) => m.coverage_p10_p90 != null);
  return (
    <ol className="ranking">
      {ordered.map((m, i) => (
        <li key={m.name} className={m.chosen ? "chosen-row" : undefined}>
          <span className="rank">{i + 1}</span>
          <div className="rank-name">
            <b>{label(task, m.name)}</b>
            <span>
              {m.chosen && <span className="pill good plain-dot">In use</span>}
              {m.eligible === false && <span className="pill bad plain-dot">Cannot win</span>}
            </span>
          </div>
          <div className="rank-bar">
            <div className="track"><i style={{ width: `${(Math.abs(m.mean) / top) * 100}%` }} /></div>
            <small>{gap(m)}</small>
          </div>
          <div className="rank-score"><b>{number(m.mean)}</b><small>score</small></div>
          {bands && <div className="rank-score"><b className={offTarget(m) ? "bad" : undefined}>{percent(m.coverage_p10_p90)}</b><small>inside range</small></div>}
        </li>
      ))}
    </ol>
  );
}

function Detail({ task }: { task: TaskReport }) {
  const picked = task.models.find((m) => m.chosen);
  const hit = picked?.coverage_p10_p90;
  return (
    <>
      <section className="answer">
        <div>
          <small>{task.title}</small>
          <h2>{label(task, task.chosen)} is in use</h2>
          <p>
            {task.best === task.chosen ? "It has the best score among the candidates that qualify." : `${label(task, task.best)} scored slightly better, but not by enough to matter, so the simpler one is kept.`}
          </p>
        </div>
        <dl>
          <div><dt>Candidates tried</dt><dd>{task.models.length}</dd></div>
          <div><dt>Cases scored</dt><dd>{task.units_scored?.toLocaleString("en-IN") ?? "–"}</dd></div>
          {hit != null && <div><dt>Actual fell in range</dt><dd>{percent(hit)}<span>aim: 80%</span></dd></div>}
          <div><dt>Data</dt><dd>{task.synthetic ? "Modelled" : "Real"}</dd></div>
        </dl>
      </section>
      {task.cautions.map((c) => <Notice tone="warn" key={c}>{c}</Notice>)}
      <Section flush title="How the candidates ranked" note={`Ranked by ${task.deciding_metric}. ${task.higher_is_better ? "A higher score is better." : "A lower score is better."}`}>
        <Ranking task={task} />
      </Section>
    </>
  );
}

const steps: [string, string, string][] = [
  ["Agree the measure", "One score is picked for each task before any result is seen.", "Lower error wins"],
  ["Test on unseen periods", "The first period is only for tuning. Every later period counts towards the score.", "No peeking"],
  ["Check the range is honest", "The forecast range should hold the actual value about eight times in ten.", "75% to 85%"],
  ["Prefer the simpler one", "If a simpler approach is close and the gap could be chance, it is chosen instead.", "Simple beats clever"],
];

const outcomes: { title: string; tone: string; points: string[] }[] = [
  { title: "Wins", tone: "good", points: ["Has the best average score on the unseen periods", "Or is simpler, close to the best, with a gap that could be chance", "Keeps its forecast range between 75% and 85%"] },
  { title: "Does not win", tone: "bad", points: ["Scores clearly worse than the best", "Is more complex without a real gain", "Has a range that is too narrow or too wide, unless every candidate does"] },
];

function Rule({ rule }: { rule: string }) {
  return (
    <>
      <section className="answer">
        <div>
          <small>Choice rule</small>
          <h2>The rule is fixed first, then the results are read</h2>
          <p>Every task is judged the same way, so no approach can be picked because someone likes it.</p>
        </div>
      </section>
      <ol className="flow">
        {steps.map(([title, text, tag], i) => (
          <li key={title}>
            <span className="flow-number">{i + 1}</span>
            <h3>{title}</h3>
            <p>{text}</p>
            <span className="tag">{tag}</span>
          </li>
        ))}
      </ol>
      <div className="grid-2">
        {outcomes.map((o) => (
          <section key={o.title} className={`outcome ${o.tone}`}>
            <h3><Icon name={o.tone === "good" ? "check" : "x"} size={16} />{o.title}</h3>
            <ul>{o.points.map((point) => <li key={point}>{point}</li>)}</ul>
          </section>
        ))}
      </div>
      <details className="card wording">
        <summary>Read the exact wording</summary>
        <p className="rule">{rule}</p>
      </details>
    </>
  );
}

export function ModelLabPage() {
  const { data, error, reload } = useApi<ModelLab>("/models");
  const [selected, setSelected] = useState<string>();
  return (
    <Page title="Model lab" lead="Which forecast is used for each job, and the evidence for choosing it.">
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
                        <span className="nav-label">{group === "synthetic" ? "Modelled market" : "Public real-world data"}</span>
                        {lab.tasks.filter((t) => t.source === group).map((t) => (
                          <button key={id(t)} type="button" aria-pressed={id(t) === id(task)} onClick={() => setSelected(id(t))}>
                            {t.title}<small>{label(t, t.chosen)} in use</small>
                          </button>
                        ))}
                      </div>
                    ))}
                  </nav>
                  <div className="lab-detail"><div><SourceTag source={task.source} /></div><Detail task={task} /></div>
                </div>
              </> },
              { key: "record", label: "Track record", content: <TrackRecordCard /> },
              { key: "ideas", label: "Tested ideas", content: <PledgesCard /> },
              { key: "rule", label: "Choice rule", content: <Rule rule={lab.rule} /> },
            ]} />
          );
        }}
      </Load>
    </Page>
  );
}
