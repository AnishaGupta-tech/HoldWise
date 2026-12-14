import type { Instrument } from "./api";

export function rupees(value: number): string {
  const size = Math.abs(value), sign = Math.round(value) < 0 ? "−" : "";
  if (size >= 1e7) return `${sign}₹${(size / 1e7).toFixed(2)} Cr`;
  if (size >= 1e5) return `${sign}₹${(size / 1e5).toFixed(2)} L`;
  return `${sign}₹${Math.round(size).toLocaleString("en-IN")}`;
}

/** ASSUMED fixed rates, for public datasets priced in other currencies. */
export const INR_PER_USD = 90;
export const INR_PER_EUR = 100;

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
  free_sale: "var(--series-neutral)",
  releasable_allotment: "var(--series-1)",
  guaranteed_block: "var(--series-2)",
  air_series: "var(--series-3)",
  direct_contract: "var(--series-4)",
};

export function share(part: number, whole: number): string {
  return whole ? `${Math.round((part / whole) * 100)}%` : "–";
}

type Cell = string | number | boolean | null | undefined;

/** Download rows as a CSV file (opens in Excel). The first row is the header. */
export function downloadCsv(name: string, header: string[], rows: Cell[][]): void {
  const quote = (value: Cell) => {
    const text = value == null ? "" : String(value);
    const safe = /^[=+\-@]/.test(text) && !/^-?\d/.test(text) ? `'${text}` : text; // no formulas
    return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
  };
  const body = [header, ...rows].map((row) => row.map(quote).join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([`﻿${body}`], { type: "text/csv;charset=utf-8" }));
  link.download = `${name}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
}

/** Short rupee figures for chart axes: ₹12L, ₹1.2Cr. */
export function rupeesShort(value: number): string {
  const size = Math.abs(value), sign = value < 0 ? "−" : "";
  if (size >= 1e7) return `${sign}₹${+(size / 1e7).toFixed(1)}Cr`;
  if (size >= 1e5) return `${sign}₹${+(size / 1e5).toFixed(1)}L`;
  if (size >= 1e3) return `${sign}₹${+(size / 1e3).toFixed(0)}K`;
  return `${sign}₹${Math.round(size)}`;
}

/** Clean axis ticks from 0 (or a negative low) to a top value. */
export function niceTicks(low: number, high: number, count = 4): number[] {
  const span = high - low || 1;
  const rough = span / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * power >= rough)! * power;
  const start = Math.floor(low / step) * step;
  const out: number[] = [];
  for (let v = start; v <= high + step * 0.001; v += step) out.push(+v.toFixed(6));
  if (out[out.length - 1] < high) out.push(out[out.length - 1] + step);
  return out;
}
