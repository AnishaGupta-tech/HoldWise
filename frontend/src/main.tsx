import "@fontsource-variable/manrope";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { Empty, Page } from "./components/ui";
import { AllocatorPage } from "./pages/AllocatorPage";
import { ContractsPage } from "./pages/ContractsPage";
import { DataHubPage } from "./pages/DataHubPage";
import { DisruptionPage } from "./pages/DisruptionPage";
import { FaresPage } from "./pages/FaresPage";
import { GuidePage } from "./pages/GuidePage";
import { LedgerPage } from "./pages/LedgerPage";
import { ModelLabPage } from "./pages/ModelLabPage";
import { MonitorPage } from "./pages/MonitorPage";
import { PortfolioPage } from "./pages/PortfolioPage";
import { PositionPage } from "./pages/PositionPage";
import { PricingPage } from "./pages/PricingPage";
import { RadarPage } from "./pages/RadarPage";
import { ReplayPage } from "./pages/ReplayPage";
import { SupplierPage } from "./pages/SupplierPage";
import { SignedIn } from "./session";
import { Shell } from "./shell";
import "./styles.css";
import { applyInitialTheme } from "./theme";

applyInitialTheme();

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
            <Route path="/monitor" element={<MonitorPage />} />
            <Route path="/contracts" element={<ContractsPage />} />
            <Route path="/disruption" element={<DisruptionPage />} />
            <Route path="/supplier/:id?" element={<SupplierPage />} />
            <Route path="/pricing/:id?" element={<PricingPage />} />
            <Route path="/fares" element={<FaresPage />} />
            <Route path="/data" element={<DataHubPage />} />
            <Route path="/guide" element={<GuidePage />} />
            <Route path="*" element={<Page title="Page not found"><Empty icon="search">This page does not exist. <Link to="/">Back to the dashboard</Link></Empty></Page>} />
          </Routes>
        </Shell>
      </BrowserRouter>
    </SignedIn>
  </StrictMode>,
);
