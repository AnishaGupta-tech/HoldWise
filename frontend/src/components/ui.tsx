import type { ReactNode } from "react";
import { type DataSource, type Instrument, type Portfolio, useApi } from "../api";
import { instrumentColor, instrumentName } from "../format";
import { Icon, type IconName } from "./brand";

export function Page({ title, lead, eyebrow, actions, children }: {
  title: string; lead?: ReactNode; eyebrow?: ReactNode; actions?: ReactNode; children: ReactNode;
}) {
  return (
    <main className="page">
      <header className="page-head">
        <div>
          {eyebrow && <div className="eyebrow">{eyebrow}</div>}
          <h1>{title}</h1>
          {lead && <p>{lead}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </header>
      {children}
    </main>
  );
}

export function Section({ title, note, aside, children, flush, className }: {
  title: ReactNode; note?: ReactNode; aside?: ReactNode; children: ReactNode; flush?: boolean; className?: string;
}) {
  return (
    <section className={["card", flush && "flush", className].filter(Boolean).join(" ")}>
      <header className="card-head">
        <div><h2 className="card-title">{title}</h2>{note && <p>{note}</p>}</div>
        {aside}
      </header>
      <div className="card-body">{children}</div>
    </section>
  );
}

export function Notice({ tone = "info", children, role = "note" }: {
  tone?: "info" | "warn" | "bad" | "good"; children: ReactNode; role?: "note" | "alert" | "status";
}) {
  const icon: IconName = tone === "good" ? "check" : tone === "info" ? "info" : "alert";
  return <div className={`notice ${tone}`} role={role}><Icon name={icon} /><div>{children}</div></div>;
}

export function Skeleton() {
  return (
    <div className="skeleton-page" aria-label="Loading" role="status">
      <div className="skeleton-row">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton tile" />)}</div>
      <div className="skeleton" />
    </div>
  );
}

export function Load<T>({ data, error, retry, children }: {
  data: T | undefined; error?: string; retry?: () => void; children: (value: T) => ReactNode;
}) {
  if (error) {
    return (
      <Notice tone="bad" role="alert">
        <b>Could not load this view.</b> {error}.
        {retry && <button className="button small" onClick={retry}><Icon name="refresh" size={14} />Try again</button>}
      </Notice>
    );
  }
  if (data === undefined) return <Skeleton />;
  return <>{children(data)}</>;
}

export type Figure = { label: string; value: string; note?: ReactNode; tone?: "good" | "risk" | "accent"; icon?: IconName };

export function Figures({ items }: { items: Figure[] }) {
  return (
    <dl className="figures">
      {items.map((item) => (
        <div key={item.label} className={item.tone}>
          <dt>{item.icon && <span className="ico"><Icon name={item.icon} size={15} /></span>}{item.label}</dt>
          <dd title={item.value}>{item.value}</dd>
          {item.note && <small>{item.note}</small>}
        </div>
      ))}
    </dl>
  );
}

export function Terms({ instrument, abstain }: { instrument: Instrument; abstain?: boolean }) {
  return (
    <span className="terms">
      <i className={abstain ? "hollow" : ""} style={abstain ? undefined : { background: instrumentColor[instrument] }} />
      {abstain ? "Cannot recommend" : instrumentName[instrument]}
    </span>
  );
}

export function Segments<T extends string>({ label, value, options, onChange }: {
  label: string; value: T; options: [T, string][]; onChange: (value: T) => void;
}) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button type="button" key={key} aria-pressed={value === key} onClick={() => onChange(key)}>{text}</button>
      ))}
    </div>
  );
}

const sourceText: Record<DataSource, string> = {
  sample: "SAMPLE", synthetic: "SYNTHETIC", uploaded: "UPLOADED", reports: "REPORTS",
};

/** Every model answer says where its numbers come from. SYNTHETIC is never hidden. */
export function SourceTag({ source }: { source: DataSource | "real data" }) {
  const text = source === "real data" ? "REAL DATA" : sourceText[source];
  return <span className={`tag tag-${source.replace(" ", "-")}`} title={source === "synthetic" ? "Simulated TBO-like market. Not TBO data." : undefined}>{text}</span>;
}

/** Choose a held position (a lot bought on contract terms). */
export function PositionPicker({ value, onChange, label = "Position" }: {
  value: string; onChange: (id: string) => void; label?: string;
}) {
  const { data } = useApi<Portfolio>("/portfolio");
  const held = (data?.positions ?? []).filter((p) => p.instrument !== "free_sale" && p.verdict === "recommend");
  return (
    <label className="picker">{label}
      <select value={value} onChange={(e) => onChange(e.target.value)} disabled={!held.length}>
        {!held.length && <option value="">Loading positions…</option>}
        {held.map((p) => <option key={p.id} value={p.id}>{p.name} · {instrumentName[p.instrument]}</option>)}
      </select>
    </label>
  );
}

export function Waiting({ text }: { text: string }) {
  return <p className="waiting" role="status"><i aria-hidden="true" />{text}</p>;
}

export function Empty({ icon = "box", children }: { icon?: IconName; children: ReactNode }) {
  return <div className="empty"><Icon name={icon} size={22} /><div>{children}</div></div>;
}

export function CsvButton({ onClick }: { onClick: () => void }) {
  return <button type="button" className="button small" onClick={onClick}><Icon name="download" size={14} />Export</button>;
}
