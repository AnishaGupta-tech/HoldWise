import type { ReactNode } from "react";
import type { Instrument } from "../api";
import { instrumentColor, instrumentName } from "../format";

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
        {actions}
      </header>
      {children}
    </main>
  );
}

export function Section({ title, note, aside, children, flush }: {
  title: string; note?: string; aside?: ReactNode; children: ReactNode; flush?: boolean;
}) {
  return (
    <section className={flush ? "card flush" : "card"}>
      <header className="card-head">
        <div><h2>{title}</h2>{note && <p>{note}</p>}</div>
        {aside}
      </header>
      <div className="card-body">{children}</div>
    </section>
  );
}

export function Load<T>({ data, error, retry, children }: {
  data: T | undefined; error?: string; retry?: () => void; children: (value: T) => ReactNode;
}) {
  if (error) {
    return (
      <div className="notice" role="alert">
        Could not load this view. {error}.
        {retry && <button onClick={retry}>Try again</button>}
      </div>
    );
  }
  if (data === undefined) return <div className="skeleton" aria-label="Loading" />;
  return <>{children(data)}</>;
}

export function Figures({ items }: {
  items: { label: string; value: string; note?: string; tone?: "good" | "risk" }[];
}) {
  return (
    <dl className="figures">
      {items.map((item) => (
        <div key={item.label} className={item.tone}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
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
