import { type KeyboardEvent, type ReactNode, useEffect, useId, useState } from "react";
import { type DataSource, type Instrument, type Portfolio, useApi } from "../api";
import { instrumentColor, instrumentName } from "../format";
import { Icon, type IconName, PRODUCT } from "./brand";

export function Page({ title, heading, lead, crumbs, tag, actions, children }: {
  title: string; heading?: string; lead?: ReactNode; crumbs?: ReactNode; tag?: ReactNode; actions?: ReactNode; children: ReactNode;
}) {
  useEffect(() => { document.title = `${title} · ${PRODUCT}`; }, [title]);
  return (
    <main className="page" id="content" tabIndex={-1}>
      <header className="page-head">
        {crumbs && <nav className="crumbs" aria-label="Breadcrumb">{crumbs}</nav>}
        <div className="page-title"><h1>{heading ?? title}</h1>{tag}</div>
      </header>
      {(lead || actions) && (
        <div className="page-bar">
          {lead ? <p>{lead}</p> : <span />}
          {actions && <div className="page-actions">{actions}</div>}
        </div>
      )}
      <div className="page-body">{children}</div>
    </main>
  );
}

/** Sections of one screen. Panels stay mounted, so a half-filled form survives a tab switch. */
export function Tabs({ label, tabs }: { label: string; tabs: { key: string; label: string; count?: number; content: ReactNode }[] }) {
  const [chosen, setChosen] = useState("");
  const base = useId();
  const active = tabs.some((t) => t.key === chosen) ? chosen : tabs[0]?.key;
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const at = tabs.findIndex((t) => t.key === active);
    const next = (at + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    setChosen(tabs[next].key);
    (e.currentTarget.children[next] as HTMLElement).focus();
  };
  return (
    <div className="tabs">
      <div className="tablist" role="tablist" aria-label={label} onKeyDown={move}>
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`${base}-tab-${t.key}`} aria-controls={`${base}-panel-${t.key}`}
            aria-selected={t.key === active} tabIndex={t.key === active ? 0 : -1} onClick={() => setChosen(t.key)}>
            {t.label}{t.count != null && <span className="count">{t.count}</span>}
          </button>
        ))}
      </div>
      {tabs.map((t) => (
        <div key={t.key} className="tabpanel" role="tabpanel" id={`${base}-panel-${t.key}`} aria-labelledby={`${base}-tab-${t.key}`} hidden={t.key !== active}>
          {t.content}
        </div>
      ))}
    </div>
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
      <div className="skeleton tile" />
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

export type Figure = { label: string; value: string; note?: ReactNode; tone?: "good" | "risk" };

export function Figures({ items }: { items: Figure[] }) {
  return (
    <dl className="figures">
      {items.map((item) => (
        <div key={item.label} className={item.tone}>
          <dt>{item.label}</dt>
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
  sample: "SAMPLE", synthetic: "MODELLED", uploaded: "UPLOADED", reports: "REPORTS",
};

/** Every model answer says where its numbers come from. Modelled data is always tagged. */
export function SourceTag({ source }: { source: DataSource | "real data" }) {
  const text = source === "real data" ? "REAL DATA" : sourceText[source];
  return <span className={`tag tag-${source.replace(" ", "-")}`} title={source === "synthetic" ? "Modelled demand and contract terms, not TBO bookings." : undefined}>{text}</span>;
}

/** True when every typed word appears in one of the fields. */
export function matches(query: string, ...fields: (string | number | null | undefined)[]) {
  const text = fields.join(" ").toLowerCase();
  return query.toLowerCase().split(/\s+/).every((word) => text.includes(word));
}

export function SearchFilter({ value, onChange, placeholder }: { value: string; onChange: (value: string) => void; placeholder: string }) {
  return <input type="search" value={value} placeholder={placeholder} aria-label={placeholder} onChange={(e) => onChange(e.target.value)} />;
}

/** A dropdown filter; the empty value means everything. */
export function SelectFilter({ label, all, value, options, onChange }: {
  label: string; all: string; value: string; options: string[]; onChange: (value: string) => void;
}) {
  return (
    <select className="filter-select" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{all}</option>
      {[...new Set(options)].sort().map((o) => <option key={o} value={o}>{o}</option>)}
    </select>
  );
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
