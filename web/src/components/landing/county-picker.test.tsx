import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { CountyPicker, type Place } from "./county-picker";

const place = (county_fips: string, name: string, state_abbr: string) => ({ county_fips, place: `${name}, ${state_abbr}`, state_abbr }) as Place;
const places = [place("13219", "Oconee", "GA"), place("13113", "Fayette", "GA"), place("01057", "Fayette", "AL"), place("29510", "St. Louis (city)", "MO"), place("35013", "Doña Ana", "NM"), place("53033", "King", "WA"), place("13303", "Washington", "GA")];

function setup() {
  const onPick = vi.fn();
  render(<CountyPicker label="First county" places={places} value={places[0]!} onPick={onPick} />);
  return { onPick, box: screen.getByRole("combobox", { name: "First county" }), user: userEvent.setup() };
}
const shown = () => screen.queryAllByRole("option").map((o) => o.textContent);

describe("CountyPicker", () => {
  it("finds a county typed the way people say it, and picks it on click", async () => {
    const { onPick, box, user } = setup();
    await user.click(box);
    await user.keyboard("Fayette county");
    expect(box).toHaveValue("Fayette county");
    expect(shown()).toEqual(["Fayette, GA", "Fayette, AL"]); // the state already on screen comes first
    await user.click(screen.getByRole("option", { name: "Fayette, GA" }));
    expect(onPick).toHaveBeenCalledWith("13113");
    expect(shown()).toEqual([]);
  });

  it.each([
    ["fayette georgia", "Fayette, GA"],
    ["Fayette, GA", "Fayette, GA"],
    ["fayette coun", "Fayette, GA"],
    ["fayette al", "Fayette, AL"],
    ["saint louis", "St. Louis (city), MO"],
    ["dona ana", "Doña Ana, NM"],
    ["washington", "Washington, GA"],
  ])("puts the best match for “%s” first", async (typed, first) => {
    const { box, user } = setup();
    await user.click(box);
    await user.keyboard(typed);
    expect(shown()[0]).toBe(first);
  });

  it("takes the highlighted county on Enter", async () => {
    const { onPick, box, user } = setup();
    await user.click(box);
    await user.keyboard("fayette{ArrowDown}{Enter}");
    expect(onPick).toHaveBeenCalledWith("01057");
  });

  it("takes the only match when you leave the box, and otherwise keeps the old county", async () => {
    const { onPick, box, user } = setup();
    await user.click(box);
    await user.keyboard("fayette ga");
    await user.tab();
    expect(onPick).toHaveBeenCalledExactlyOnceWith("13113");
    await user.click(box);
    await user.keyboard("fayette");
    await user.tab();
    expect(onPick).toHaveBeenCalledTimes(1);
    expect(box).toHaveValue("Oconee, GA");
  });

  it("says so when nothing matches", async () => {
    const { box, user } = setup();
    expect(box).toHaveAttribute("aria-expanded", "false");
    await user.click(box);
    await user.keyboard("fayette kentucky");
    expect(box).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/No county here matches/)).toBeInTheDocument();
  });
});
