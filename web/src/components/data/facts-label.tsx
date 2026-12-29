import type { ReactNode } from "react";

import { ErrorState } from "@/components/data/panel";
import { apiGet } from "@/lib/api";
import { fmtNum, fmtPct } from "@/lib/format";
import { useApi } from "@/lib/use-api";

export interface FactsRow {
  label: string;
  value: ReactNode;
  /** Value as a percent of the U.S. figure. */
  ofUs?: number | null;
}

const pctOfUs = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? "" : `${Math.round(v)}%`);

/** The nutrition-label layout: place, one headline fact, rows against the U.S. rate, footnote. */
export function FactsLabel({ place, detail, headline, rows, children }: { place: string; detail?: ReactNode; headline: { intro: string; label: string; value: string }; rows: FactsRow[]; children?: ReactNode }) {
  return (
    <section aria-label={`Health Facts: ${place}`} className="@container w-full max-w-[24rem] self-start border-2 border-ink bg-page px-2.5 pt-1.5 pb-2.5 text-[15px] leading-[1.3] text-ink">
      <p className="border-b border-ink pb-1 text-[17.2cqw] leading-none font-black tracking-[-0.045em] whitespace-nowrap">Health Facts</p>
      <h3 className="mt-0.5 text-[17px] tracking-[-0.01em]">{place}</h3>
      {detail ? <p className="text-[17px]">{detail}</p> : null}
      <div className="mt-1.5 border-t-[12px] border-ink pt-1">
        <p className="text-[14px] font-black">{headline.intro}</p>
        <p className="flex flex-wrap items-end justify-between gap-x-2 border-b-[6px] border-ink pb-0.5 leading-none font-black tracking-[-0.03em]">
          <span className="text-[34px]">{headline.label}</span>
          <span className="tabular text-[44px] leading-[0.9]">{headline.value}</span>
        </p>
      </div>
      <table className="tabular w-full">
        <caption className="sr-only">{place}: value and percent of the U.S. figure</caption>
        <thead>
          <tr>
            <th scope="col" className="sr-only">
              Measure
            </th>
            <th scope="col" className="py-0.5 text-right text-[13px] font-black whitespace-nowrap">
              % of U.S.*
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-t border-ink">
              <th scope="row" className="py-1 pr-2 text-left font-normal">
                <span className="font-black">{r.label}</span> {r.value}
              </th>
              <td className="py-1 text-right align-top font-black">{pctOfUs(r.ofUs)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-1 border-t-[12px] border-ink pt-1.5 text-[12.5px] leading-[1.35]">{children}</div>
    </section>
  );
}

const COUNTY_ROWS: [string, string][] = [
  ["BPHIGH", "High blood pressure"],
  ["OBESITY", "Obesity"],
  ["LPA", "No physical activity"],
  ["CSMOKING", "Smoking"],
  ["ACCESS2", "No health insurance"],
  ["FOODINSECU", "Food insecurity"],
  ["SLEEP", "Short sleep"],
  ["TEETHLOST", "Lost all teeth (65+)"],
];

/** "for 2023, or 2022 for short sleep": each CDC release takes a few measures from the year before. */
function estimateYears(by: Map<string, ProfileRow>): string {
  const rows: [string, string][] = [["DIABETES", "Diabetes"], ...COUNTY_ROWS];
  const shown = rows.flatMap(([id, label]) => {
    const r = by.get(id);
    return r?.value == null ? [] : [{ label: label.toLowerCase(), year: r.year }];
  });
  if (!shown.length) return "";
  const latest = Math.max(...shown.map((r) => r.year));
  const older = shown.filter((r) => r.year !== latest);
  if (!older[0]) return ` for ${latest}`;
  return ` for ${latest}, or ${older[0].year} for ${new Intl.ListFormat("en-US").format(older.map((r) => r.label))}`;
}

export interface ProfileRow {
  measure_id: string;
  short_name: string;
  category: string;
  year: number;
  value: number | null;
  low_ci: number | null;
  high_ci: number | null;
  state_median: number | null;
  us_value: number | null;
}

export function useCountyProfile(fips: string | null, valueType: string) {
  return useApi<ProfileRow[]>(fips ? `profile:${fips}:${valueType}` : null, (s) => apiGet("/api/places/profile", { county_fips: fips ?? "", value_type: valueType }, s));
}

/** One county's label. It says "adults with", so it shows actual shares (crude rates). Measures CDC did not publish for the county say so instead of disappearing. */
export function CountyLabel({ fips, place, population }: { fips: string; place: string; population: number | null }) {
  const profile = useCountyProfile(fips, "CrdPrv");
  if (profile.error)
    return (
      <div className="w-full max-w-[24rem] self-start border-2 border-ink bg-page">
        <ErrorState error={profile.error} onRetry={profile.reload} />
      </div>
    );
  if (!profile.data) return <div role="status" aria-label={`Loading ${place}`} aria-busy="true" className="h-[34rem] w-full max-w-[24rem] border-2 border-ink bg-page" />;
  const by = new Map(profile.data.data.map((r) => [r.measure_id, r]));
  const diabetes = by.get("DIABETES");
  return (
    <FactsLabel
      place={place}
      detail={`Population ${fmtNum(population)}`}
      headline={{ intro: "Adults with diagnosed", label: "Diabetes", value: fmtPct(diabetes?.value) }}
      rows={COUNTY_ROWS.map(([id, label]) => {
        const r = by.get(id);
        return { label, value: r?.value == null ? "not published" : fmtPct(r.value), ofUs: r?.value != null && r.us_value ? (r.value / r.us_value) * 100 : null };
      })}
    >
      <p>
        * 100% means the same rate as the country. These are CDC&rsquo;s modeled estimates{estimateYears(by)}. They aren&rsquo;t adjusted for age, so places with older residents tend to run higher.
        {diabetes?.low_ci != null ? ` The true diabetes rate is likely between ${fmtPct(diabetes.low_ci)} and ${fmtPct(diabetes.high_ci)}.` : ""}
      </p>
    </FactsLabel>
  );
}
