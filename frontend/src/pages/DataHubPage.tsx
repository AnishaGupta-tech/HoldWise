import { type FormEvent, useState } from "react";
import { type Ingest, type Rebuild, request, type UploadedDatasets, useApi } from "../api";
import { Icon } from "../components/brand";
import { Empty, Load, Notice, Page, Section, SourceTag, Waiting } from "../components/ui";
import { day } from "../format";
import { useUser } from "../session";

const LIMIT = 50 * 1024 * 1024;
const NEW = "";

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
    <Page title="Data hub" eyebrow="Govern"
      lead="Upload your own bookings and supplier terms. Each file is checked against the published table layout; a dataset that passes can replace the simulated market for every screen.">
      <Load data={data} error={error} retry={reload}>
        {(hub) => (
          <>
            <Section title="Upload a table" note={<>CSV or Parquet, at most 50 MB, with amounts in rupees (INR). Files are read as data only. To try it: run <code>PYTHONPATH=. uv run python scripts/demo_upload.py</code>, upload <code>data/processed/demo/resort_bookings.csv</code> as <b>bookings</b> and <code>data/processed/demo/resort_supplier_terms_inr.csv</code> as <b>supplier terms</b> under one dataset, then rebuild. The supplier terms are assumed, not real.</>}>
              {!canUpload ? <p className="muted">Uploading needs the buyer or approver role.</p> : (
                <form className="drop" onSubmit={upload}>
                  <div className="drop-head"><span className="ico"><Icon name="upload" /></span><div><b>Add a CSV or Parquet file</b><small>Every row is checked against the published layout before anything changes.</small></div></div>
                  <div className="fields">
                    <label>Table<select value={kind} onChange={(e) => setKind(e.target.value)}>
                      {hub.kinds.map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}</select></label>
                    <label>Dataset<select value={target} onChange={(e) => setTarget(e.target.value)}>
                      <option value={NEW}>New dataset</option>
                      {hub.datasets.map((d) => <option key={d.dataset_id} value={d.dataset_id}>Add to {d.dataset_id}</option>)}</select></label>
                    <label>File<input type="file" accept=".csv,.parquet" required onChange={(e) => setFile(e.target.files?.[0])} /></label>
                    <button className="button primary" disabled={busy || !file}>{busy ? "Checking…" : "Upload and check"}</button>
                  </div>
                </form>
              )}
            </Section>
            {busy && <Waiting text="Checking every row…" />}
            {failure && <Notice tone="bad" role="alert">{failure}</Notice>}
            {checked && <Checked r={checked} />}
            <Section flush title="Datasets" note="Rebuilding forecasts and plans on a dataset switches every screen to it.">
              {hub.datasets.length === 0 ? <Empty icon="data">Nothing uploaded yet. Every screen shows the simulated market.</Empty> : (
                <div className="scroll"><table>
                  <thead><tr><th>Dataset</th><th>Tables</th><th>Coverage</th><th /></tr></thead>
                  <tbody>{hub.datasets.map((d) => (
                    <tr key={d.dataset_id}>
                      <td><b>{d.dataset_id}</b>{d.active && <> <SourceTag source="uploaded" /></>}<small>{d.active ? "In use on every screen" : ""}</small></td>
                      <td className="reason">{Object.entries(d.tables).map(([k, t]) => <div key={k}>{k.replace(/_/g, " ")}<small>{t.file} · {t.rows.toLocaleString("en-IN")} rows</small></div>)}</td>
                      <td>{Object.entries(d.tables).map(([k, t]) => <Coverage key={k} value={t.coverage} />)}</td>
                      <td className="num">{user.role === "approver"
                        ? <button className="button" disabled={!!rebuilding} onClick={() => rebuild(d.dataset_id)}>{rebuilding === d.dataset_id ? "Rebuilding…" : d.active ? "Rebuild again" : "Rebuild"}</button>
                        : <small>Approver rebuilds</small>}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              )}
            </Section>
            {rebuilding && <Waiting text="Forecasting and planning on the uploaded data…" />}
            {rebuilt && (
              <Notice tone={rebuilt.switched ? "good" : "warn"} role="status">
                {rebuilt.switched
                  ? <>Rebuilt on {rebuilt.dataset_id} in {rebuilt.seconds} s: {rebuilt.lots} lots, {rebuilt.positions} positions on contract terms. Verdict: {rebuilt.verdict}{rebuilt.reasons.length ? ` (${rebuilt.reasons.join("; ")})` : ""}. Every screen now shows UPLOADED data; reloading…</>
                  : <>Not switched: {rebuilt.reasons.join("; ") || rebuilt.verdict}.</>}
              </Notice>
            )}
          </>
        )}
      </Load>
    </Page>
  );
}
