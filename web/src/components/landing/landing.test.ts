import { textOn } from "@/lib/chart";
import { placeName, STATES, unpublishedStates } from "@/lib/geo";

import { compareCounties, extremes } from "./landing";

type Place = Parameters<typeof compareCounties>[0];
const place = (county_fips: string, name: string, value: number, low_ci: number, high_ci: number) => ({ county_fips, place: name, value, low_ci, high_ci }) as Place;

const oconee = place("13219", "Oconee, GA", 8.3, 7.2, 9.4);
const randolph = place("13243", "Randolph, GA", 18.9, 16.5, 21.3);

describe("compareCounties", () => {
  it("names the higher county first, whichever order they were picked in", () => {
    const expected = "Diabetes is 2.3 times as common in Randolph, GA as in Oconee, GA.";
    expect(compareCounties(oconee, randolph)).toBe(expected);
    expect(compareCounties(randolph, oconee)).toBe(expected);
  });

  it("says the gap is uncertain when the likely ranges overlap", () => {
    expect(compareCounties(oconee, place("13059", "Clarke, GA", 9.9, 9.0, 11.0))).toBe(
      "Clarke, GA has the higher diabetes estimate, but the likely ranges overlap, so the gap may not be real.",
    );
  });

  it("asks for a second county when both are the same", () => {
    expect(compareCounties(oconee, oconee)).toBe("Pick two counties to compare them.");
  });
});

describe("placeName", () => {
  it("tells a city from the county that shares its name", () => {
    expect(placeName("24005", "Baltimore")).toBe("Baltimore");
    expect(placeName("24510", "Baltimore")).toBe("Baltimore (city)");
  });
});

describe("unpublishedStates", () => {
  const all = STATES.map((s) => s.abbr);

  it("names the states with no published county", () => {
    const published = all.filter((s) => s !== "KY" && s !== "PA");
    expect(unpublishedStates(published)).toBe("CDC published no county estimates of this measure for Kentucky or Pennsylvania.");
    expect(unpublishedStates(published, "diabetes")).toBe("CDC published no county estimates of diabetes for Kentucky or Pennsylvania.");
  });

  it("says nothing when every state is there", () => {
    expect(unpublishedStates([...all, "GA"])).toBe("");
  });
});

describe("textOn", () => {
  it("picks a readable color on both ends of the correlation scale", () => {
    expect(textOn([242, 242, 242])).toBe("#000000");
    expect(textOn([168, 18, 74])).toBe("#ffffff");
    expect(textOn([20, 76, 156])).toBe("#ffffff");
  });
});

describe("extremes", () => {
  const counties = Array.from({ length: 12 }, (_, i) => ({ id: `c${i}`, label: `County ${i}`, value: i + 1 }));

  it("keeps the five highest and five lowest, with the U.S. rate in its place", () => {
    expect(extremes(counties, 6.5).map((r) => r.value)).toEqual([12, 11, 10, 9, 8, 6.5, 5, 4, 3, 2, 1]);
  });

  it("puts the U.S. first when every county is lower", () => {
    expect(extremes(counties, 20)[0]).toMatchObject({ id: "us", value: 20 });
  });

  it("shows each county once in a small state", () => {
    expect(extremes(counties.slice(0, 3), null).map((r) => r.id)).toEqual(["c2", "c1", "c0"]);
  });
});
