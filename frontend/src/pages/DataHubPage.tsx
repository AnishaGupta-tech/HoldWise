import { type FormEvent, useState } from "react";
import { type Ingest, type Rebuild, request, type UploadedDatasets, useApi } from "../api";
import { Icon } from "../components/brand";
import { Empty, Load, Notice, Page, Section, Waiting } from "../components/ui";
import { day } from "../format";
import { useUser } from "../session";

const LIMIT = 50 * 1024 * 1024;
const NEW = "";

const about: Record<string, string> = {
  bookings: "Past bookings: what sold, for which dates, at what price",
  supplier_terms: "Contract prices, release dates and payments",
  searches: "What agents searched for, including what was not booked",
  events: "Festivals and disruptions that moved demand",
  inventory_snapshots: "What was available to book on each day",
};
const words = (text: string) => text.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Coverage({ value }: { value?: Record<string, (string | null)[]> | null }) {
  if (!value || !Object.keys(value).length) return <span className="muted">–</span>;
  return <>{Object.entries(value).map(([column, [from, to]]) => (
    <div key={column}>{from ? day(from) : "?"} to {to ? day(to) : "?"}<small>{column.replace(/_/g, " ")}</small></div>
  ))}</>;
}

function Checked({ r }: { r: Ingest }) {
  return (
    <Section title={r.accepted ? `Accepted: ${r.file}` : `Not accepted: ${r.file}`}
      note={`${r.kind}${r.rows != null ? ` · ${r.rows.toLocaleString("en-IN")} rows` : ""}${r.dataset_id ? ` · dataset ${r.dataset_id}` : ""}`}
      aside={r.verdict && <span className={`pill ${r.verdict === "ready" ? "on_track" : "behind"}`}>{r.verdict}</span>}>
      {[...r.errors, ...r.reasons].length > 0 && <ul className="reasons">{[...new Set([...r.errors, ...r.reasons])].map((e) => <li key={e}>{e}</li>)}</ul>}
      {r.missing_optional.length > 0 && <p className="muted">Optional columns not supplied (their features are switched off): {r.missing_optional.join(", ")}.</p>}
      {r.coverage && <div><b>Coverage</b><Coverage value={r.coverage} /></div>}
      {r.row_errors.length > 0 && (
        <div className="scroll"><table>
          <thead><tr><th className="num">Row</th><th>Column</th><th>Check</th><th>Value</th></tr></thead>
          <tbody>{r.row_errors.map((e, i) => (
            <tr key={i}><td className="num">{e.row ?? "–"}</td><td>{e.column ?? "–"}</td><td>{e.check}</td><td><code>{e.value ?? ""}</code></td></tr>
          ))}</tbody>
        </table>
        <p className="muted">Row 1 is the first data row under the header. At most 200 errors are listed.</p></div>
      )}
    </Section>
  );
}

export function DataHubPage() {
  const user = useUser();
  const { data, error, reload } = useApi<UploadedDatasets>("/datasets");
  const [kind, setKind] = useState("bookings");
  const [target, setTarget] = useState(NEW);
  const [file, setFile] = useState<File>();
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState<Ingest>();
  const [failure, setFailure] = useState<string>();
  const [rebuilding, setRebuilding] = useState<string>();
  const [rebuilt, setRebuilt] = useState<Rebuild>();

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setChecked(undefined); setFailure(undefined);
    if (file.size > LIMIT) { setFailure("The file is larger than 50 MB."); return; }
    const form = new FormData();
    form.append("file", file);
    form.append("kind", kind);
    if (target) form.append("dataset_id", target);
    setBusy(true);
    try {
      setChecked(await request<Ingest>("/datasets", form));
      reload();
    } catch (reason) {
      setFailure((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function rebuild(id: string) {
    setRebuilding(id); setRebuilt(undefined); setFailure(undefined);
    try {
      const result = await request<Rebuild>(`/datasets/${id}/rebuild`, {});
      setRebuilt(result);
      if (result.switched) window.setTimeout(() => window.location.reload(), 2500);
    } catch (reason) {
      setFailure((reason as Error).message);
    } finally {
      setRebuilding(undefined);
    }
  }

  const canUpload = user.role !== "viewer";
  return (
    <Page title="Data hub" lead="Bring your own bookings and supplier terms, and plan every screen on them.">
      <Load data={data} error={error} retry={reload}>
        {(hub) => {
          const active = hub.datasets.find((d) => d.active);
          return (
            <>
              <section className="answer">
                <div>
                  <small>In use on every screen</small>
                  <h2>{active ? `Your dataset ${active.dataset_id}` : "Modelled market"}</h2>
                  <p>{active ? "Forecasts and plans are built on the files you uploaded." : "Upload your files below to replace it with your own numbers."}</p>
                </div>
                <dl>
                  <div><dt>Datasets uploaded</dt><dd>{hub.datasets.length}</dd></div>
                  <div><dt>Money in</dt><dd>₹ INR</dd></div>
                </dl>
              </section>

              <ol className="flow three">
                <li><span className="flow-number">1</span><h3>Upload</h3><p>Add one table at a time, as CSV or Parquet.</p></li>
                <li><span className="flow-number">2</span><h3>Check</h3><p>Every row is checked. Problems are listed with their row numbers.</p></li>
                <li><span className="flow-number">3</span><h3>Switch</h3><p>An approver rebuilds, and every screen moves to your data.</p></li>
              </ol>

              <Section title="Upload a table" note="Nothing changes on screen until the data is checked and rebuilt.">
                {!canUpload ? <p className="muted">Uploading needs the buyer or approver role.</p> : (
                  <form className="upload" onSubmit={upload}>
                    <fieldset className="choices">
                      <legend>What is in the file?</legend>
                      {hub.kinds.map((k) => (
                        <label key={k} className={kind === k ? "on" : undefined}>
                          <input type="radio" name="kind" value={k} checked={kind === k} onChange={() => setKind(k)} />
                          <b>{words(k)}</b><small>{about[k]}</small>
                        </label>
                      ))}
                    </fieldset>
                    <label className={over ? "dropzone over" : "dropzone"}
                      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
                      onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0]); }}>
                      <input type="file" className="sr-only" accept=".csv,.parquet" onChange={(e) => setFile(e.target.files?.[0])} />
                      <Icon name="data" size={24} />
                      <b>{file ? file.name : "Drop a file here, or click to choose"}</b>
                      <small>{file ? `${(file.size / 1024 / 1024).toFixed(1)} MB · click to change` : "CSV or Parquet, up to 50 MB"}</small>
                    </label>
                    <div className="upload-actions">
                      <label className="picker">Add to
                        <select value={target} onChange={(e) => setTarget(e.target.value)}>
                          <option value={NEW}>A new dataset</option>
                          {hub.datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.dataset_id}</option>)}</select></label>
                      <button className="button primary" disabled={busy || !file}>{busy ? "Checking…" : "Upload and check"}</button>
                    </div>
                  </form>
                )}
              </Section>
              {busy && <Waiting text="Checking every row…" />}
              {failure && <Notice tone="bad" role="alert">{failure}</Notice>}
              {checked && <Checked r={checked} />}
              {rebuilding && <Waiting text="Forecasting and planning on the uploaded data…" />}
              {rebuilt && (
                <Notice tone={rebuilt.switched ? "good" : "warn"} role="status">
                  {rebuilt.switched
                    ? <>Rebuilt on {rebuilt.dataset_id} in {rebuilt.seconds} s: {rebuilt.lots} lots, {rebuilt.positions} positions on contract terms. Verdict: {rebuilt.verdict}{rebuilt.reasons.length ? ` (${rebuilt.reasons.join("; ")})` : ""}. Every screen now shows your data; reloading…</>
                    : <>Not switched: {rebuilt.reasons.join("; ") || rebuilt.verdict}.</>}
                </Notice>
              )}

              <Section title="Your datasets">
                {hub.datasets.length === 0 ? <Empty icon="data">Nothing uploaded yet.</Empty> : (
                  <div className="datasets">{hub.datasets.map((d) => (
                    <article key={d.dataset_id} className={d.active ? "dataset active" : "dataset"}>
                      <header>
                        <b>{d.dataset_id}</b>
                        {d.active && <span className="pill good plain-dot">In use</span>}
                        {user.role === "approver"
                          ? <button className="button small" disabled={!!rebuilding} onClick={() => rebuild(d.dataset_id)}>{rebuilding === d.dataset_id ? "Rebuilding…" : d.active ? "Rebuild again" : "Use this dataset"}</button>
                          : <small>An approver can switch to it</small>}
                      </header>
                      <ul>{Object.entries(d.tables).map(([k, t]) => (
                        <li key={k}>
                          <div><b>{words(k)}</b><small>{t.file} · {t.rows.toLocaleString("en-IN")} rows</small></div>
                          <div className="covers"><Coverage value={t.coverage} /></div>
                        </li>
                      ))}</ul>
                    </article>
                  ))}</div>
                )}
              </Section>
            </>
          );
        }}
      </Load>
    </Page>
  );
}
