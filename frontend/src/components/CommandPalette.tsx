import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Position } from "../api";
import { instrumentName } from "../format";
import { groups } from "../shell";
import { Icon, type IconName } from "./brand";

type Item = { key: string; group: string; label: string; hint?: string; icon: IconName; run: () => void };

export function CommandPalette({ positions, onClose }: { positions: Position[]; onClose: () => void }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const go = (to: string) => () => { navigate(to); onClose(); };

  const items = useMemo<Item[]>(() => {
    const pages = groups.flatMap((g) => g.links.map(([to, label, icon]) => ({ key: to, group: "Pages", label, hint: g.title, icon, run: go(to) })));
    const held = positions.filter((p) => p.verdict === "recommend" && p.instrument !== "free_sale")
      .sort((a, b) => b.incremental_profit - a.incremental_profit)
      .map((p) => ({ key: p.id, group: "Positions", label: p.name, hint: instrumentName[p.instrument], icon: "box" as IconName, run: go(`/positions/${p.id}`) }));
    const q = query.trim().toLowerCase();
    const all = [...pages, ...held];
    return (q ? all.filter((i) => `${i.label} ${i.hint ?? ""}`.toLowerCase().includes(q)) : [...pages, ...held.slice(0, 6)]).slice(0, 40);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, positions]);

  useEffect(() => setActive(0), [query]);
  useEffect(() => { list.current?.querySelector(".on")?.scrollIntoView({ block: "nearest" }); }, [active]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(items.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(0, a - 1)); }
    else if (e.key === "Enter") items[active]?.run();
  };

  let last = "";
  return (
    <div className="palette-backdrop" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search" onMouseDown={(e) => e.stopPropagation()} onKeyDown={onKey}>
        <div className="palette-input">
          <Icon name="search" size={17} />
          <input autoFocus placeholder="Search pages and positions…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search" />
          <kbd>esc</kbd>
        </div>
        <ul ref={list} role="listbox">
          {items.length === 0 && <li className="empty">No matches for “{query}”.</li>}
          {items.map((item, i) => {
            const head = item.group !== last ? item.group : undefined;
            last = item.group;
            return (
              <li key={`${item.group}-${item.key}`} role="option" aria-selected={i === active}>
                {head && <div className="group-label">{head}</div>}
                <button className={i === active ? "on" : undefined} onMouseMove={() => setActive(i)} onClick={item.run}>
                  <Icon name={item.icon} />{item.label}{item.hint && <small>{item.hint}</small>}
                </button>
              </li>
            );
          })}
        </ul>
        <div className="palette-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span><kbd>⌘</kbd><kbd>K</kbd> toggle</span></div>
      </div>
    </div>
  );
}
