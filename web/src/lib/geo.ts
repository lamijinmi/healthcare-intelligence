/** U.S. states + DC (Census ANSI codes). Mirrors services/geography.py. */
export const STATES: readonly { abbr: string; name: string; fips: string }[] = [
  ["AL", "Alabama", "01"], ["AK", "Alaska", "02"], ["AZ", "Arizona", "04"], ["AR", "Arkansas", "05"],
  ["CA", "California", "06"], ["CO", "Colorado", "08"], ["CT", "Connecticut", "09"], ["DE", "Delaware", "10"],
  ["DC", "District of Columbia", "11"], ["FL", "Florida", "12"], ["GA", "Georgia", "13"], ["HI", "Hawaii", "15"],
  ["ID", "Idaho", "16"], ["IL", "Illinois", "17"], ["IN", "Indiana", "18"], ["IA", "Iowa", "19"],
  ["KS", "Kansas", "20"], ["KY", "Kentucky", "21"], ["LA", "Louisiana", "22"], ["ME", "Maine", "23"],
  ["MD", "Maryland", "24"], ["MA", "Massachusetts", "25"], ["MI", "Michigan", "26"], ["MN", "Minnesota", "27"],
  ["MS", "Mississippi", "28"], ["MO", "Missouri", "29"], ["MT", "Montana", "30"], ["NE", "Nebraska", "31"],
  ["NV", "Nevada", "32"], ["NH", "New Hampshire", "33"], ["NJ", "New Jersey", "34"], ["NM", "New Mexico", "35"],
  ["NY", "New York", "36"], ["NC", "North Carolina", "37"], ["ND", "North Dakota", "38"], ["OH", "Ohio", "39"],
  ["OK", "Oklahoma", "40"], ["OR", "Oregon", "41"], ["PA", "Pennsylvania", "42"], ["RI", "Rhode Island", "44"],
  ["SC", "South Carolina", "45"], ["SD", "South Dakota", "46"], ["TN", "Tennessee", "47"], ["TX", "Texas", "48"],
  ["UT", "Utah", "49"], ["VT", "Vermont", "50"], ["VA", "Virginia", "51"], ["WA", "Washington", "53"],
  ["WV", "West Virginia", "54"], ["WI", "Wisconsin", "55"], ["WY", "Wyoming", "56"],
].map(([abbr, name, fips]) => ({ abbr: abbr as string, name: name as string, fips: fips as string }));

const BY_ABBR = new Map(STATES.map((s) => [s.abbr, s]));

export const DEFAULT_GEO = "GA";

export function isGeo(value: string | null | undefined): value is string {
  return !!value && (value === "US" || BY_ABBR.has(value));
}

/** County-equivalents numbered 500 and up are independent cities; six share a name with the county around them. */
export function placeName(fips: string, name: string): string {
  return Number(fips.slice(2)) >= 500 ? `${name} (city)` : name;
}

export function geoName(abbr: string): string {
  return abbr === "US" ? "United States" : (BY_ABBR.get(abbr)?.name ?? abbr);
}

/** CDC skips whole states for some measures, so a chart of "all" counties has to say which ones it lacks. */
export function unpublishedStates(published: Iterable<string>, measure = "this measure"): string {
  const have = new Set(published);
  const missing = STATES.filter((s) => !have.has(s.abbr)).map((s) => s.name);
  return missing.length ? `CDC published no county estimates of ${measure} for ${new Intl.ListFormat("en-US", { type: "disjunction" }).format(missing)}.` : "";
}
