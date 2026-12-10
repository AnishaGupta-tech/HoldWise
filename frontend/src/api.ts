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

/** A written note from ml/reports, opened as text in a new tab. */
export const note = (name: string) => `/api/reports/${name}`;

export async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, body === undefined ? undefined : body instanceof FormData
    ? { method: "POST", body }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (response.status === 401 && path !== "/login" && path !== "/signup" && path !== "/me") window.location.reload();
  if (!response.ok) {
    const detail = await response.json().then((b: { detail?: unknown }) => b.detail).catch(() => undefined);
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

/** GET `path` (nothing while it is null). */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let stale = false;
    setError(undefined);
    if (path === null) return;
    request<T>(path)
      .then((value) => { if (!stale) setData(value); })
      .catch((reason: Error) => { if (!stale) setError(reason.message); });
    return () => { stale = true; };
  }, [path, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}
