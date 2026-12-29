/** Number and date formatting. Missing values render as an em dash, never as 0. */

const DASH = "—";

function finite(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function fmtPct(value: number | null | undefined, digits = 1): string {
  return finite(value) ? `${value.toFixed(digits)}%` : DASH;
}

export function fmtNum(value: number | null | undefined, digits = 0): string {
  return finite(value)
    ? value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: "negative" })
    : DASH;
}

export function fmtMoney(value: number | null | undefined): string {
  return finite(value) ? `$${Math.round(value).toLocaleString("en-US")}` : DASH;
}

/** "2026-10-17" -> "17 Oct 2026". A timestamp shows the day it was for the reader, not the UTC day. */
export function fmtDate(value: string | null | undefined): string {
  if (!value) return DASH;
  // ClinicalTrials.gov often gives only a year or a month: never invent the missing part.
  if (/^\d{4}$/.test(value)) return value;
  if (/^\d{4}-\d{2}$/.test(value)) return fmtDate(`${value}-01`).slice(3);
  const dateOnly = value.length === 10;
  const date = new Date(dateOnly ? `${value}T00:00:00Z` : value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 10);
  // Newer ICU data abbreviates September as "Sept" in en-GB; keep three-letter months throughout.
  return date.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: dateOnly ? "UTC" : undefined }).replace("Sept", "Sep");
}

/** Signed difference in percentage points, e.g. "+0.8 pp". */
export function fmtPp(value: number | null | undefined, digits = 1): string {
  if (!finite(value)) return DASH;
  const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
  return `${sign}${Math.abs(value).toFixed(digits)} pp`;
}

/** Signed relative difference, e.g. "+4.2%". */
export function fmtRelative(value: number | null | undefined, digits = 1): string {
  if (!finite(value)) return DASH;
  const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
  return `${sign}${Math.abs(value).toFixed(digits)}%`;
}

/** Precision that fits the magnitude, for tables mixing percentages, ratios and dollars. */
export function fmtStat(value: number | null | undefined): string {
  if (!finite(value)) return DASH;
  if (value === 0) return "0";
  const abs = Math.abs(value);
  const digits = abs >= 1000 ? 0 : abs >= 10 ? 1 : abs >= 1 ? 2 : 3;
  return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: "negative" });
}

/** p-values: three decimals, floored at "<0.001" (exact tiny values imply false precision). */
export function fmtP(value: number | null | undefined): string {
  if (!finite(value)) return DASH;
  return value < 0.001 ? "<0.001" : value.toFixed(3);
}

export function median(values: number[]): number {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!sorted.length) return Number.NaN;
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? (sorted[mid] as number) : ((sorted[mid - 1] as number) + (sorted[mid] as number)) / 2;
}

export function plural(n: number, word: string, pluralWord = `${word}s`): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? word : pluralWord}`;
}
