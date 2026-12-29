import { FactsLabel } from "@/components/data/facts-label";
import { fmtNum, fmtPct } from "@/lib/format";
import type { CountyValue } from "@/lib/types";

export interface Standing {
  rank: number;
  of: number;
  /** Share of the counties with a lower estimate, rounded down so the top county never reads "100%". */
  higherThan: number;
}

/** Where a county falls among `rows`. 1 is the highest rate, and tied counties share a rank. */
export function countyStanding(fips: string, rows: CountyValue[]): Standing | null {
  const value = rows.find((r) => r.county_fips === fips)?.value;
  if (value == null) return null;
  const values = rows.flatMap((r) => (r.value == null ? [] : [r.value]));
  return {
    rank: 1 + values.filter((v) => v > value).length,
    of: values.length,
    higherThan: Math.floor((100 * values.filter((v) => v < value).length) / values.length),
  };
}

function againstUs(county: CountyValue, us: number): string {
  const range = "The county’s likely range";
  if (county.low_ci != null && county.low_ci > us) return `${range} is above the U.S. figure of ${fmtPct(us)}.`;
  if (county.high_ci != null && county.high_ci < us) return `${range} is below the U.S. figure of ${fmtPct(us)}.`;
  return `${range} includes the U.S. figure of ${fmtPct(us)}, so the difference may not be real.`;
}

const ofUs = (value: number | null | undefined, us: number | null | undefined) => (value != null && us ? (value / us) * 100 : null);

/** One county on one measure: its rate, and where that places it in the state and the country. */
export function StandingLabel({
  place,
  measure,
  stateName,
  county,
  usValue,
  estimate,
  other,
  inState,
  inCountry,
}: {
  place: string;
  measure: string;
  stateName: string;
  county: CountyValue;
  usValue: number | null;
  estimate: string;
  other: { label: string; value: number | null; us: number | null } | null;
  inState: Standing | null;
  inCountry: Standing | null;
}) {
  return (
    <FactsLabel
      place={place}
      detail={`Population ${fmtNum(county.total_population)}`}
      headline={{ intro: `${estimate}, ${county.year}`, label: measure, value: fmtPct(county.value) }}
      rows={[
        { label: estimate, value: fmtPct(county.value), ofUs: ofUs(county.value, usValue) },
        ...(other ? [{ label: other.label, value: fmtPct(other.value), ofUs: ofUs(other.value, other.us) }] : []),
        { label: "Likely range", value: county.low_ci == null ? "not published" : `${fmtPct(county.low_ci)} to ${fmtPct(county.high_ci)}` },
        { label: `Rank in ${stateName}`, value: inState ? `${inState.rank} of ${inState.of}` : "not published" },
        ...(inCountry ? [{ label: "Nationwide", value: `higher than ${inCountry.higherThan}% of ${fmtNum(inCountry.of)} counties` }] : []),
      ]}
    >
      <p>
        * 100% means the same rate as the country. {county.value != null && usValue != null ? againstUs(county, usValue) : ""} Rank 1 is the highest rate. Counties close together may be tied in reality.
      </p>
    </FactsLabel>
  );
}
