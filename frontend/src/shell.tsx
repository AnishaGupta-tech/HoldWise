import { type ReactNode, useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { type DataSource, type Monitor, type Portfolio, useApi } from "./api";
import { CommandPalette } from "./components/CommandPalette";
import { Icon, type IconName, Wordmark } from "./components/brand";
import { day } from "./format";
import { useSignOut, useUser } from "./session";

export const groups: { title: string; links: [string, string, IconName][] }[] = [
  { title: "Overview", links: [["/", "Dashboard", "portfolio"], ["/monitor", "Position monitor", "monitor"], ["/contracts", "Contracts", "contracts"]] },
  { title: "Decide", links: [["/radar", "Opportunity radar", "radar"], ["/allocator", "Allocator", "allocator"], ["/disruption", "Disruption desk", "disruption"], ["/pricing", "Pricing desk", "pricing"], ["/fares", "Fare outlook", "trend"]] },
  { title: "Negotiate", links: [["/supplier", "Supplier desk", "supplier"]] },
  { title: "Evidence", links: [["/replay", "Season replay", "replay"], ["/models", "Model lab", "models"]] },
  { title: "Govern", links: [["/ledger", "Decision ledger", "ledger"], ["/data", "Data hub", "data"]] },
  { title: "Help", links: [["/guide", "Guide", "info"]] },
];

const notices: Record<DataSource, [string, string] | undefined> = {
  sample: ["Sample data", "SAMPLE data. These figures are not model output or TBO data."],
  synthetic: ["Modelled market", "Demand and contract terms are modelled. Upload your bookings in the Data hub to plan on your own."],
  uploaded: ["Uploaded dataset", "Forecasts and plans are built on your uploaded dataset."],
  reports: undefined,
};

export function Shell({ children }: { children: ReactNode }) {
  const user = useUser();
  const signOut = useSignOut();
  const { pathname } = useLocation();
  const { data } = useApi<Portfolio>("/portfolio");
  const notice = data && notices[data.source];
  const due = useApi<Monitor>("/monitor").data?.release_decisions_due ?? 0;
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
      <a className="skip" href="#content">Skip to content</a>
      <aside className="sidebar">
        <NavLink to="/" className="home"><Wordmark /></NavLink>
        {notice && (
          <Link className="workspace" to="/data" title={notice[1]}>
            <span className="chip-icon"><Icon name="data" size={16} /></span>
            <span><b>{notice[0]}</b><small>As of {day(data!.as_of)} · INR</small></span>
          </Link>
        )}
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
      <div className="workarea">
        <header className="topbar">
          <button type="button" className="search-trigger" onClick={() => setPalette(true)}>
            <Icon name="search" size={16} /><span>Search pages and positions</span><kbd>⌘K</kbd>
          </button>
          <div className="topbar-end">
          <Link className="round bell" to="/monitor" title={due ? `${due} release decisions due within 14 days` : "No decisions due"} aria-label="Decisions due">
            <Icon name="bell" size={17} />{due > 0 && <b />}
          </Link>
          <div className="account">
            <span className="avatar" aria-hidden="true">{user.name.slice(0, 1).toUpperCase()}</span>
            <span className="who"><b>{user.name}</b><small>{user.role}</small></span>
            <button type="button" className="icon-button" onClick={signOut} aria-label="Sign out" title="Sign out"><Icon name="out" size={16} /></button>
          </div>
          </div>
        </header>
        <div className="main">{children}</div>
      </div>
      {palette && <CommandPalette positions={data?.positions ?? []} onClose={() => setPalette(false)} />}
    </div>
  );
}
