import { useState } from "react";
import { Link } from "react-router-dom";
import type { Monitor } from "../api";
import { day, instrumentName } from "../format";
import { Icon } from "./brand";

export type Row = Monitor["positions"][number];
export type Lane = "due" | "behind" | "on_track" | "ahead";

export const laneOf = (r: Row): Lane => (r.release_decision_due ? "due" : r.status);
export const shortId = (id: string) => id.replace(/-\d{4}-\d{2}-\d{2}$/, "");
export const byDeadline = (a: Row, b: Row) => (a.days_to_release ?? 1e9) - (b.days_to_release ?? 1e9);

const lanes: { key: Lane; title: string; empty: string; verb?: string; to: (id: string) => string }[] = [
  { key: "due", title: "Decide now", empty: "No release date within 14 days.", verb: "Decide", to: (id) => `/positions/${id}` },
  { key: "behind", title: "Behind pace", empty: "Nothing is behind the expected range.", verb: "Review", to: (id) => `/positions/${id}` },
  { key: "on_track", title: "On track", empty: "Nothing is inside the expected range.", to: (id) => `/positions/${id}` },
  { key: "ahead", title: "Ahead of pace", empty: "Nothing is above the expected range.", verb: "Check price", to: (id) => `/pricing/${id}` },
];

function Ticket({ r, lane }: { r: Row; lane: (typeof lanes)[number] }) {
  const air = r.instrument === "air_series";
  const left = r.days_to_release;
  return (
    <li className={`ticket ${lane.key}`}>
      <div className="ticket-top">
        <Link className="ticket-id" to={`/positions/${r.id}`}>{shortId(r.id)}</Link>
        <span className="chip">{instrumentName[r.instrument]}</span>
      </div>
      <div className="who-cell">
        <span className="chip-icon"><Icon name={air ? "plane" : "bed"} size={16} /></span>
        <span><b>{r.destination}, week of {day(r.week_start)}</b><small>{r.booked_to_date} booked of {r.units} units</small></span>
      </div>
      <p className="ticket-when"><Icon name="clock" size={13} />{left == null ? "No release" : left < 0 ? "Release date passed" : `${left} days to release`}</p>
      {lane.verb && (
        <div className="ticket-actions">
          <Link className={`button small ${lane.key === "due" ? "warm" : ""}`} to={lane.to(r.id)}>{lane.verb}</Link>
          <Link className="button small" to={`/supplier/${r.id}`}>Terms</Link>
        </div>
      )}
    </li>
  );
}

/** Every held position, in the column that says what it needs. */
export function Board({ rows }: { rows: Row[] }) {
  const [open, setOpen] = useState<Lane>();
  return (
    <div className="board">
      {lanes.map((lane) => {
        const list = rows.filter((r) => laneOf(r) === lane.key).sort(byDeadline);
        const shown = open === lane.key ? list : list.slice(0, 3);
        return (
          <section key={lane.key} className={`lane ${lane.key}`} aria-label={lane.title}>
            <h2><i />{lane.title}<span>{list.length}</span></h2>
            {list.length === 0 ? <p className="lane-empty">{lane.empty}</p> : <ul>{shown.map((r) => <Ticket key={r.id} r={r} lane={lane} />)}</ul>}
            {list.length > 3 && (
              <button type="button" className="lane-more" onClick={() => setOpen(open === lane.key ? undefined : lane.key)}>
                {open === lane.key ? "Show fewer" : `Show all ${list.length}`}
              </button>
            )}
          </section>
        );
      })}
    </div>
  );
}

/** A row of places to look at; "All" first. */
export function PlaceFilter({ places, value, onChange }: { places: string[]; value: string; onChange: (place: string) => void }) {
  return (
    <div className="pillbar" role="group" aria-label="Destination">
      {["", ...places].map((p) => (
        <button type="button" key={p || "all"} aria-pressed={value === p} onClick={() => onChange(p)}>{p || "All destinations"}</button>
      ))}
    </div>
  );
}
