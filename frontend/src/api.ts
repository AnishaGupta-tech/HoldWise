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

export async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, body === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json() as Promise<T>;
}

export function useApi<T>(path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let stale = false;
    setError(undefined);
    request<T>(path)
      .then((value) => { if (!stale) setData(value); })
      .catch((reason: Error) => { if (!stale) setError(reason.message); });
    return () => { stale = true; };
  }, [path, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}
