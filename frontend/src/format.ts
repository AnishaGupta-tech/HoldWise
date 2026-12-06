import type { Instrument } from "./api";

export function rupees(value: number): string {
  const size = Math.abs(value);
  if (size >= 1e7) return `₹${(value / 1e7).toFixed(2)} Cr`;
  if (size >= 1e5) return `₹${(value / 1e5).toFixed(2)} L`;
  return `₹${Math.round(value).toLocaleString("en-IN")}`;
}

export function day(value: string): string {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: "numeric",
  });
}

export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);
}

export const instrumentName: Record<Instrument, string> = {
  free_sale: "Free sale",
  releasable_allotment: "Releasable allotment",
  guaranteed_block: "Guaranteed block",
  air_series: "Air series",
  direct_contract: "Direct contract",
};

export const instrumentColor: Record<Instrument, string> = {
  free_sale: "var(--muted)",
  releasable_allotment: "var(--series-1)",
  guaranteed_block: "var(--series-2)",
  air_series: "var(--series-3)",
  direct_contract: "var(--ink)",
};

export function share(part: number, whole: number): string {
  return whole ? `${Math.round((part / whole) * 100)}%` : "–";
}
