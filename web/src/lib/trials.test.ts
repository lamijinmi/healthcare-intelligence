import { countBy, describeSearch, parseSearchParams, splitList, studiesByState, studyUrl, topConditions } from "./trials";
import type { StudyLocation } from "./types";

const loc = (nct_id: string, state_abbr: string | null, country = "United States"): StudyLocation => ({
  nct_id,
  state_abbr,
  country,
  facility: null,
  city: null,
  state: null,
  lat: null,
  lon: null,
});

describe("studyUrl", () => {
  it("builds registry links only from valid NCT IDs", () => {
    expect(studyUrl("NCT03548935")).toBe("https://clinicaltrials.gov/study/NCT03548935");
    expect(studyUrl("NCT0354893")).toBeNull();
    expect(studyUrl("javascript:alert(1)")).toBeNull();
    expect(studyUrl("NCT03548935/../../evil")).toBeNull();
  });
});

describe("list helpers", () => {
  it("splits pipe-delimited registry fields", () => {
    expect(splitList("Semaglutide| Placebo |")).toEqual(["Semaglutide", "Placebo"]);
    expect(splitList("Placebo|Drug A|Placebo")).toEqual(["Placebo", "Drug A"]);
    expect(splitList(null)).toEqual([]);
  });

  it("counts largest first with a stable alphabetical tie-break", () => {
    expect(countBy(["b", "a", "b", null, "a", "c"], (x) => x)).toEqual([
      ["a", 2],
      ["b", 2],
      ["c", 1],
    ]);
  });
});

describe("topConditions", () => {
  it("merges case variants, counts each study once and keeps the common spelling", () => {
    const rows = [
      { nct_id: "N1", condition: "Obesity" },
      { nct_id: "N1", condition: "obesity" },
      { nct_id: "N2", condition: "Obesity" },
      { nct_id: "N3", condition: "Hypertension" },
      { nct_id: "N3", condition: " " },
    ];
    expect(topConditions(rows)).toEqual([
      { label: "Obesity", studies: 2 },
      { label: "Hypertension", studies: 1 },
    ]);
  });
});

describe("studiesByState", () => {
  it("counts distinct studies per state and ignores sites outside the U.S.", () => {
    const counts = studiesByState([loc("N1", "GA"), loc("N1", "GA"), loc("N2", "GA"), loc("N2", "AL"), loc("N3", "ON", "Canada"), loc("N4", null)]);
    expect(Object.fromEntries(counts)).toEqual({ GA: 2, AL: 1 });
  });
});

describe("search descriptions", () => {
  it("tolerates malformed stored parameters", () => {
    expect(parseSearchParams("{not json")).toEqual({ condition: "", intervention: "", state: "", statuses: [], phases: [] });
    expect(parseSearchParams(JSON.stringify({ condition: 3, statuses: ["RECRUITING", 7] })).statuses).toEqual(["RECRUITING"]);
  });

  it("produces a human title and scope", () => {
    const raw = JSON.stringify({ condition: "asthma", intervention: "", state: "Georgia", statuses: ["RECRUITING"], phases: [] });
    expect(describeSearch(raw)).toEqual({ title: "Asthma", scope: "Sites in Georgia · 1 status filter" });
    expect(describeSearch(JSON.stringify({ intervention: "semaglutide" }))).toEqual({ title: "Semaglutide", scope: "Anywhere in the U.S." });
  });
});
