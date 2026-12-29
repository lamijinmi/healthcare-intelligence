/** Pure helpers for ClinicalTrials.gov registry records (kept separate so they can be unit-tested). */

import type { StudyLocation, TrialResults } from "@/lib/types";

export const SPONSOR_CLASS: Record<string, string> = {
  INDUSTRY: "Industry",
  NIH: "NIH",
  FED: "Other U.S. federal",
  OTHER_GOV: "Other government",
  INDIV: "Individual",
  NETWORK: "Network",
  OTHER: "Academic, hospital or nonprofit",
  AMBIG: "Ambiguous",
  UNKNOWN: "Unknown",
};

export const STUDY_TYPE: Record<string, string> = {
  INTERVENTIONAL: "Interventional",
  OBSERVATIONAL: "Observational",
  EXPANDED_ACCESS: "Expanded access",
};

const NCT_RE = /^NCT\d{8}$/;

/** Registry link built from a validated NCT ID, never from free text. */
export function studyUrl(nctId: string): string | null {
  return NCT_RE.test(nctId) ? `https://clinicaltrials.gov/study/${nctId}` : null;
}

/** "a|b|a" -> ["a", "b"], trimmed; empties and repeats removed (sponsors sometimes list an item twice). */
export function splitList(value: string | null | undefined): string[] {
  const items = (value ?? "").split("|").map((s) => s.trim());
  return [...new Set(items.filter(Boolean))];
}

/** Counts by key, largest first; ties keep alphabetical order so the output is stable. */
export function countBy<T>(items: readonly T[], key: (item: T) => string | null | undefined): [string, number][] {
  const counts = new Map<string, number>();
  for (const item of items) {
    const k = key(item);
    if (k) counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

/**
 * Most-listed conditions, counting each study once per condition. Spelling variants that differ
 * only by case are merged and shown with their most common spelling.
 */
export function topConditions(conditions: TrialResults["conditions"], limit = 10): { label: string; studies: number }[] {
  const byKey = new Map<string, { studies: Set<string>; spellings: Map<string, number> }>();
  for (const { nct_id, condition } of conditions) {
    const label = condition?.trim();
    if (!label) continue;
    const key = label.toLowerCase();
    const entry = byKey.get(key) ?? { studies: new Set<string>(), spellings: new Map<string, number>() };
    entry.studies.add(nct_id);
    entry.spellings.set(label, (entry.spellings.get(label) ?? 0) + 1);
    byKey.set(key, entry);
  }
  return [...byKey.values()]
    .map((e) => ({ label: [...e.spellings.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "", studies: e.studies.size }))
    .sort((a, b) => b.studies - a.studies || a.label.localeCompare(b.label))
    .slice(0, limit);
}

export interface SearchParams {
  condition: string;
  intervention: string;
  state: string;
  statuses: string[];
  phases: string[];
}

/** Reads the stored search parameters; tolerates missing or malformed JSON. */
export function parseSearchParams(raw: string | null | undefined): SearchParams {
  const empty: SearchParams = { condition: "", intervention: "", state: "", statuses: [], phases: [] };
  try {
    const p = JSON.parse(raw ?? "{}") as Partial<Record<keyof SearchParams, unknown>>;
    const str = (v: unknown) => (typeof v === "string" ? v : "");
    const list = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
    return { condition: str(p.condition), intervention: str(p.intervention), state: str(p.state), statuses: list(p.statuses), phases: list(p.phases) };
  } catch {
    return empty;
  }
}

/** Human title and scope for a stored search, e.g. "Obesity" / "Sites in Georgia · 2 status filters". */
export function describeSearch(raw: string | null | undefined): { title: string; scope: string } {
  const p = parseSearchParams(raw);
  const terms = [p.condition, p.intervention].filter(Boolean).join(" + ");
  const title = terms ? terms.charAt(0).toUpperCase() + terms.slice(1) : "Registry search";
  const filters = [
    p.statuses.length ? `${p.statuses.length} status filter${p.statuses.length > 1 ? "s" : ""}` : "",
    p.phases.length ? `${p.phases.length} phase filter${p.phases.length > 1 ? "s" : ""}` : "",
  ].filter(Boolean);
  return { title, scope: [p.state ? `Sites in ${p.state}` : "Anywhere in the U.S.", ...filters].join(" · ") };
}

/** Number of distinct studies with at least one U.S. site in each state (USPS code). */
export function studiesByState(locations: readonly StudyLocation[]): Map<string, number> {
  const sets = new Map<string, Set<string>>();
  for (const loc of locations) {
    if (loc.country !== "United States" || !loc.state_abbr) continue;
    const set = sets.get(loc.state_abbr) ?? new Set<string>();
    set.add(loc.nct_id);
    sets.set(loc.state_abbr, set);
  }
  return new Map([...sets.entries()].map(([st, set]) => [st, set.size]));
}
