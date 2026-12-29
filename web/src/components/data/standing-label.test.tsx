import { render, screen } from "@testing-library/react";

import type { CountyValue } from "@/lib/types";

import { countyStanding, StandingLabel } from "./standing-label";

const county = (county_fips: string, value: number | null, low_ci = 0, high_ci = 100) => ({ county_fips, county_name: county_fips, state_abbr: "GA", year: 2023, value, low_ci, high_ci, total_population: 46167, lat: null, lon: null }) satisfies CountyValue;

describe("countyStanding", () => {
  const rows = [county("a", 18), county("b", 14), county("c", 14), county("d", 9), county("e", null)];

  it("gives tied counties the same rank and leaves out counties with no estimate", () => {
    expect(countyStanding("b", rows)).toMatchObject({ rank: 2, of: 4 });
    expect(countyStanding("c", rows)).toMatchObject({ rank: 2, of: 4 });
    expect(countyStanding("e", rows)).toBeNull();
  });

  it("never says a county is higher than 100% of counties", () => {
    const many = Array.from({ length: 1000 }, (_, i) => county(String(i), i));
    expect(countyStanding("999", many)?.higherThan).toBe(99);
    expect(countyStanding("0", many)?.higherThan).toBe(0);
  });
});

describe("StandingLabel", () => {
  const show = (low: number, high: number) =>
    render(
      <StandingLabel
        place="Colquitt, GA"
        measure="Diabetes"
        stateName="Georgia"
        county={county("13071", 14.8, low, high)}
        usValue={10.3}
        estimate="Age-adjusted"
        other={{ label: "Actual share", value: 16.7, us: 11.7 }}
        inState={{ rank: 41, of: 159, higherThan: 74 }}
        inCountry={{ rank: 230, of: 2956, higherThan: 92 }}
      />,
    );

  it("shows the rate, both estimates, the rank and the place nationwide", () => {
    show(12.8, 16.7);
    const label = screen.getByRole("region", { name: "Health Facts: Colquitt, GA" });
    for (const text of ["14.8%", "144%", "16.7%", "143%", "41 of 159", "higher than 92% of 2,956 counties"]) expect(label).toHaveTextContent(text);
    expect(label).toHaveTextContent("likely range is above the U.S. figure of 10.3%");
  });

  it("admits it when the likely range includes the U.S. figure", () => {
    show(9.1, 16.7);
    expect(screen.getByText(/includes the U\.S\. figure of 10\.3%, so the difference may not be real/)).toBeInTheDocument();
  });
});
