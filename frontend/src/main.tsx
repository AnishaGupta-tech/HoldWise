import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/manrope/600.css";
import "@fontsource/manrope/700.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { Page } from "./components/ui";
import { AllocatorPage } from "./pages/AllocatorPage";
import { LedgerPage } from "./pages/LedgerPage";
import { ModelLabPage } from "./pages/ModelLabPage";
import { PortfolioPage } from "./pages/PortfolioPage";
import { PositionPage } from "./pages/PositionPage";
import { RadarPage } from "./pages/RadarPage";
import { ReplayPage } from "./pages/ReplayPage";
import { SignedIn } from "./session";
import { Shell } from "./shell";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SignedIn>
      <BrowserRouter>
        <Shell>
          <Routes>
            <Route path="/" element={<PortfolioPage />} />
            <Route path="/radar" element={<RadarPage />} />
            <Route path="/positions/:id" element={<PositionPage />} />
            <Route path="/allocator" element={<AllocatorPage />} />
            <Route path="/replay" element={<ReplayPage />} />
            <Route path="/models" element={<ModelLabPage />} />
            <Route path="/ledger" element={<LedgerPage />} />
            <Route path="*" element={<Page title="Page not found"><p><Link to="/">Back to the portfolio</Link></p></Page>} />
          </Routes>
        </Shell>
      </BrowserRouter>
    </SignedIn>
  </StrictMode>,
);
