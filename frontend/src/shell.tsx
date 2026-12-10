import { type ReactNode, useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { type DataSource, type Monitor, type Portfolio, useApi } from "./api";
import { CommandPalette } from "./components/CommandPalette";
import { actions } from "./components/Inbox";
import { Icon, type IconName, Wordmark } from "./components/brand";
import { day } from "./format";
import { useSignOut, useUser } from "./session";

export const groups: { title: string; links: [string, string, IconName][] }[] = [
  { title: "Overview", links: [["/", "Portfolio", "portfolio"], ["/monitor", "Position monitor", "monitor"], ["/contracts", "Contracts", "contracts"]] },
  { title: "Decide", links: [["/radar", "Opportunity radar", "radar"], ["/allocator", "Allocator", "allocator"], ["/disruption", "Disruption desk", "disruption"], ["/pricing", "Pricing desk", "pricing"], ["/fares", "Fare outlook", "trend"]] },
  { title: "Negotiate", links: [["/supplier", "Supplier desk", "supplier"]] },
  { title: "Evidence", links: [["/replay", "Season replay", "replay"], ["/models", "Model lab", "models"]] },
  { title: "Govern", links: [["/ledger", "Decision ledger", "ledger"], ["/data", "Data hub", "data"]] },
];

const notices: Record<DataSource, [string, string] | undefined> = {
  sample: ["Sample data", "SAMPLE data. These figures are not model output or TBO data."],
  synthetic: ["Synthetic market", "SYNTHETIC: a simulated TBO-like market with known demand. Not TBO data."],
  uploaded: ["Uploaded dataset", "UPLOADED: forecasts and plans built on your uploaded dataset. Not TBO data unless you uploaded it."],
  reports: undefined,
};

export function Shell({ children }: { children: ReactNode }) {
  const user = useUser();
  const signOut = useSignOut();
  const { pathname } = useLocation();
  const { data } = useApi<Portfolio>("/portfolio");
  const notice = data && notices[data.source];
  const monitor = useApi<Monitor>("/monitor");
  const due = monitor.data ? actions(monitor.data).filter((a) => a.urgent).length : 0;
  const [palette, setPalette] = useState(false);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((v) => !v); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);

  useEffect(() => { document.querySelector(".main")?.scrollTo({ top: 0 }); }, [pathname]);

  return (
    <div className="app">
      <header className="appbar">
        <NavLink to="/" className="home"><Wordmark /></NavLink>
        <button className="search-trigger" onClick={() => setPalette(true)}>
          <Icon name="search" size={15} /><span>Search pages and positions</span><kbd>⌘K</kbd>
        </button>
        <div className="appbar-right">
          {notice && <span className={`source ${data!.source}`} title={notice[1]}><i />{notice[0]}</span>}
          {data && <span className="asof hide-sm">As of {day(data.as_of)} · INR</span>}
          <Link className="icon-button bell" to="/monitor" title={due ? `${due} release decisions due within 14 days` : "No decisions due"} aria-label="Decisions due">
            <Icon name="bell" size={17} />{due > 0 && <b>{due}</b>}
          </Link>
          <div className="account">
            <span className="avatar" aria-hidden="true">{user.name.slice(0, 1).toUpperCase()}</span>
            <span className="who"><b>{user.name}</b><small>{user.role}</small></span>
            <button className="icon-button" onClick={signOut} aria-label="Sign out" title="Sign out"><Icon name="out" size={16} /></button>
          </div>
        </div>
      </header>
      <div className="frame">
        <aside className="sidebar">
          <nav className="nav" aria-label="Main">
            {groups.map((g) => (
              <div key={g.title} className="nav-group">
                <span className="nav-label">{g.title}</span>
                {g.links.map(([to, label, icon]) => (
                  <NavLink key={to} to={to} end={to === "/"}>
                    <Icon name={icon} />{label}
                    {to === "/monitor" && due > 0 && <span className="count" aria-label={`${due} due`}>{due}</span>}
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>
        </aside>
        <div className="main">{children}</div>
      </div>
      {palette && <CommandPalette positions={data?.positions ?? []} onClose={() => setPalette(false)} />}
    </div>
  );
}
