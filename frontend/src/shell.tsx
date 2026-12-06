import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { type Portfolio, useApi } from "./api";
import { Icon, Wordmark } from "./components/brand";
import { day } from "./format";
import { useSignOut, useUser } from "./session";

const groups = [
  { title: "Overview", links: [["/", "Portfolio", "portfolio"]] },
  { title: "Decide", links: [["/radar", "Opportunity radar", "radar"], ["/allocator", "Allocator", "allocator"]] },
  { title: "Evidence", links: [["/replay", "Season replay", "replay"], ["/models", "Model lab", "models"]] },
  { title: "Govern", links: [["/ledger", "Decision ledger", "ledger"]] },
] as const;

const planned = ["Supplier desk", "Pricing desk", "Position monitor", "Disruption desk", "Data hub"];

const notices = {
  sample: "Sample data. These figures are not model output or TBO data.",
  synthetic: "Simulated TBO-like market with known demand. Not TBO data.",
  uploaded: undefined,
};

export function Shell({ children }: { children: ReactNode }) {
  const user = useUser();
  const signOut = useSignOut();
  const { data } = useApi<Portfolio>("/portfolio");
  const notice = data && notices[data.source];
  return (
    <div className="shell">
      <aside>
        <NavLink to="/" className="home"><Wordmark /></NavLink>
        <nav>
          {groups.map((group) => (
            <div key={group.title}>
              <span className="group">{group.title}</span>
              {group.links.map(([to, label, icon]) => <NavLink key={to} to={to} end><Icon name={icon} />{label}</NavLink>)}
            </div>
          ))}
          <details>
            <summary>Planned ({planned.length})</summary>
            <ul>{planned.map((label) => <li key={label}>{label}</li>)}</ul>
          </details>
        </nav>
        <div className="account">
          <span className="avatar" aria-hidden="true">{user.name.slice(0, 1).toUpperCase()}</span>
          <span className="who"><b>{user.name}</b><small>{user.role}</small></span>
          <button onClick={signOut} aria-label="Sign out" title="Sign out"><Icon name="out" /></button>
        </div>
      </aside>
      <div className="content">
        <div className="topbar">
          <span className="source">{notice && <><i />{notice}</>}</span>
          <span>{data && `As of ${day(data.as_of)}`} · INR</span>
        </div>
        {children}
      </div>
    </div>
  );
}
