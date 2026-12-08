import { Link } from "react-router-dom";
import type { Monitor } from "../api";
import { day } from "../format";
import { Icon, type IconName } from "./brand";
import { Empty } from "./ui";

export type Action = { key: string; to: string; title: string; detail: string; urgent: boolean; kind: "due" | "behind" | "ahead" };

/** What needs a person today, from the position monitor. */
export function actions(m: Monitor): Action[] {
  const out: Action[] = [];
  for (const r of m.positions) {
    const where = `${r.destination}, week of ${day(r.week_start)}`;
    if (r.release_decision_due && r.release_by) {
      out.push({
        key: `${r.id}-release`, to: `/positions/${r.id}`, urgent: true, kind: "due",
        title: `Release decision: ${where}`,
        detail: `Last day to hand units back is ${day(r.release_by)} (${r.days_to_release} days). ${r.booked_to_date} of ${r.units} units booked; ${r.status === "behind" ? "pace is behind" : "pace is " + r.status.replace("_", " ")}.`,
      });
    } else if (r.status === "behind") {
      out.push({
        key: `${r.id}-behind`, to: `/positions/${r.id}`, urgent: false, kind: "behind",
        title: `Behind pace: ${where}`,
        detail: `${r.booked_to_date} booked against ${r.expected_to_date.p10} to ${r.expected_to_date.p90} expected by now.${r.release_by && (r.days_to_release ?? -1) >= 0 ? ` Release possible until ${day(r.release_by)}.` : " No release left: consider a lower price."}`,
      });
    } else if (r.status === "ahead") {
      out.push({
        key: `${r.id}-ahead`, to: `/pricing/${r.id}`, urgent: false, kind: "ahead",
        title: `Ahead of pace: ${where}`,
        detail: `${r.booked_to_date} booked, above the ${r.expected_to_date.p90} expected at the 90th percentile. Check whether a higher price pays.`,
      });
    }
  }
  return out.sort((a, b) => Number(b.urgent) - Number(a.urgent));
}

const icons: Record<Action["kind"], IconName> = { due: "clock", behind: "alert", ahead: "trend" };

export function Inbox({ monitor, limit = 8 }: { monitor: Monitor; limit?: number }) {
  const list = actions(monitor);
  if (!list.length) return <Empty icon="check">Nothing needs a decision today. Every held position is on pace and no release date is within 14 days.</Empty>;
  return (
    <>
      <ul className="inbox">{list.slice(0, limit).map((a) => (
        <li key={a.key}>
          <Link to={a.to}>
            <span className={`dot ${a.kind}`} aria-label={a.urgent ? "Due" : "Watch"}><Icon name={icons[a.kind]} size={15} /></span>
            <span><b>{a.title}</b><small>{a.detail}</small></span>
            <Icon name="chevron" size={15} className="go" />
          </Link>
        </li>
      ))}</ul>
      {list.length > limit && <Link className="more" to="/monitor">View all {list.length} items <Icon name="arrow" size={14} /></Link>}
    </>
  );
}
