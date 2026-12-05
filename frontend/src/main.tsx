import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { type Portfolio, useApi } from "./api";
import { AllocatorPage } from "./pages/AllocatorPage";
import { LedgerPage } from "./pages/LedgerPage";
import { PortfolioPage } from "./pages/PortfolioPage";
import { PositionPage } from "./pages/PositionPage";
import { RadarPage } from "./pages/RadarPage";
import "./styles.css";

const live = [["/", "Portfolio"], ["/radar", "Opportunity radar"], ["/allocator", "Allocator"], ["/ledger", "Decision ledger"]];
const later = ["Supplier desk", "Pricing desk", "Position monitor", "Disruption desk", "Season replay", "Model lab", "Data hub"];

const notices = {
  sample: "Sample data. These figures are not model output or TBO data.",
  synthetic: "Simulated data. These figures are not TBO data.",
  uploaded: undefined,
};

function Banner() {
  const { data } = useApi<Portfolio>("/portfolio");
  const text = data && notices[data.source];
  return text ? <div className="banner">{text}</div> : null;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <nav>
        <strong>Inventory Desk</strong>
        {live.map(([to, label]) => <NavLink key={to} to={to} end>{label}</NavLink>)}
        <span className="later">Not built yet</span>
        {later.map((label) => <span key={label} className="off">{label}</span>)}
      </nav>
      <div className="body">
        <Banner />
        <Routes>
          <Route path="/" element={<PortfolioPage />} />
          <Route path="/radar" element={<RadarPage />} />
          <Route path="/positions/:id" element={<PositionPage />} />
          <Route path="/allocator" element={<AllocatorPage />} />
          <Route path="/ledger" element={<LedgerPage />} />
          <Route path="*" element={<main><h1>Page not found</h1></main>} />
        </Routes>
      </div>
    </BrowserRouter>
  </StrictMode>,
);
