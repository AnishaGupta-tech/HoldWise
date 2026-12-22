import { useCallback, useEffect, useState } from "react";
import type { components } from "./api-types";

type S = components["schemas"];
export type Position = S["Position"];
export type Portfolio = S["Portfolio"];
export type PositionDetail = S["PositionDetail"];
export type OpportunityMap = S["OpportunityMap"];
export type Allocation = S["Allocation"];
export type Ledger = S["Ledger"];
export type Instrument = S["Instrument"];
export type DecisionAction = S["DecisionAction"];
export type User = S["User"];
export type Replay = S["Replay"];
export type ModelLab = S["ModelLab"];
export type TaskReport = S["TaskReport"];
export type DataSource = S["DataSource"];
export type StressResult = S["StressResult"];
export type TermValue = S["TermValue"];
export type NegotiationBrief = S["NegotiationBrief"];
export type Pricing = S["Pricing"];
export type Monitor = S["Monitor"];
export type Ingest = S["Ingest"];
export type UploadedDatasets = S["UploadedDatasets"];
export type Rebuild = S["Rebuild"];
export type OfferEvaluation = S["OfferEvaluation"];
export type OfferRequest = S["OfferRequest"];
export type OfferComparison = S["OfferComparison"];
export type ReleaseAdvice = S["ReleaseAdvice"];
export type DirectCandidates = S["DirectCandidates"];
export type Sensitivity = S["Sensitivity"];
export type Explanation = S["Explanation"];
export type RiskEvents = S["RiskEvents"];
export type FareOutlook = S["FareOutlook"];
export type TrackRecord = S["TrackRecord"];
export type Replan = S["Replan"];
export type Pledges = S["Pledges"];


export async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, body === undefined ? undefined : body instanceof FormData
    ? { method: "POST", body }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (response.status === 401 && path !== "/login" && path !== "/signup" && path !== "/me") window.location.reload();
  if (path === "/login" || path === "/signup" || path === "/logout") clearCache();
  if (!response.ok) {
    const detail = await response.json().then((b: { detail?: unknown }) => b.detail).catch(() => undefined);
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

const CACHE_PREFIX = "hw:";
const memory = new Map<string, unknown>();

function cached<T>(path: string): T | undefined {
  if (memory.has(path)) return memory.get(path) as T;
  try {
    const stored = sessionStorage.getItem(CACHE_PREFIX + path);
    if (stored) { const value = JSON.parse(stored) as T; memory.set(path, value); return value; }
  } catch { /* storage unavailable or full: run without the saved copy */ }
  return undefined;
}

function remember(path: string, value: unknown) {
  memory.set(path, value);
  try { sessionStorage.setItem(CACHE_PREFIX + path, JSON.stringify(value)); } catch { /* too large: memory only */ }
}

/** Forget saved responses (on sign-in or sign-out, so nobody sees another user's data). */
export function clearCache() {
  memory.clear();
  try {
    Object.keys(sessionStorage).filter((k) => k.startsWith(CACHE_PREFIX)).forEach((k) => sessionStorage.removeItem(k));
  } catch { /* nothing to clear */ }
}

/**
 * GET `path` (nothing while it is null). Shows the last response for the path straight away,
 * then replaces it when the fresh one arrives. A failed refresh keeps the last response on screen.
 */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>(
    () => ({ path, data: path === null ? undefined : cached<T>(path) }),
  );
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let stale = false;
    if (path === null) { setState({ path, data: undefined }); return; }
    setState((old) => (old.path === path ? { ...old, error: undefined } : { path, data: cached<T>(path) }));
    request<T>(path)
      .then((value) => { remember(path, value); if (!stale) setState({ path, data: value }); })
      .catch((reason: Error) => { if (!stale) setState((old) => ({ path, data: old.path === path ? old.data : cached<T>(path), error: reason.message })); });
    return () => { stale = true; };
  }, [path, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const current = state.path === path;
  const data = current ? state.data : path === null ? undefined : cached<T>(path);
  // With a saved copy on screen a failed refresh is not an error page.
  return { data, error: current && data === undefined ? state.error : undefined, reload };
}
