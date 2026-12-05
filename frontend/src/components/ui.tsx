import type { ReactNode } from "react";
import type { Instrument } from "../api";
import { instrumentColor, instrumentName } from "../format";

export function Page({ title, lead, children }: { title: string; lead?: string; children: ReactNode }) {
  return (
    <main>
      <header className="page-head">
        <h1>{title}</h1>
        {lead && <p>{lead}</p>}
      </header>
      {children}
    </main>
  );
}

export function Load<T>({ data, error, retry, children }: {
  data: T | undefined; error?: string; retry?: () => void; children: (value: T) => ReactNode;
}) {
  if (error) {
    return (
      <div className="notice" role="alert">
        Could not load this view. {error}. Check that the API is running.
        {retry && <button onClick={retry}>Try again</button>}
      </div>
    );
  }
  if (data === undefined) return <div className="notice">Loading…</div>;
  return <>{children(data)}</>;
}

export function Figures({ items }: { items: { label: string; value: string; note?: string }[] }) {
  return (
    <dl className="figures">
      {items.map((item) => (
        <div key={item.label}>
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
      <i style={{ background: abstain ? "transparent" : instrumentColor[instrument] }} />
      {abstain ? "Cannot recommend" : instrumentName[instrument]}
    </span>
  );
}
