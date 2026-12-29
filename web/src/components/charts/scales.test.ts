import { binShares, logScaleTicks } from "./stats";
import { niceDomain } from "./trend";

describe("niceDomain", () => {
  it("pads and snaps to round steps so axis ticks are readable", () => {
    const { lo, hi, ticks } = niceDomain(8900, 12957);
    expect(lo).toBe(8000);
    expect(hi).toBe(14000);
    expect(ticks).toEqual([8000, 10000, 12000, 14000]);
  });

  it("handles percentages and degenerate input", () => {
    expect(niceDomain(9.5, 12.3).ticks).toEqual([9, 10, 11, 12, 13]);
    expect(niceDomain(Number.NaN, 1)).toEqual({ lo: 0, hi: 1, ticks: [0, 1] });
    const flat = niceDomain(5, 5);
    expect(flat.lo).toBeLessThan(5);
    expect(flat.hi).toBeGreaterThan(5);
  });
});

describe("logScaleTicks", () => {
  it("returns 1-2-5 ticks that bracket the data", () => {
    expect(logScaleTicks(25, 9488)).toEqual([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]);
  });
});

describe("binShares", () => {
  it("returns shares that sum to 100% for each series", () => {
    const bins = binShares([1, 2, 2, 3], [1, 1, 2, 3, 4, 5], 4);
    const sum = (k: "focus" | "national") => bins.reduce((a, b) => a + b[k], 0);
    expect(sum("focus")).toBeCloseTo(100);
    expect(sum("national")).toBeCloseTo(100);
  });

  it("returns no bins without data", () => {
    expect(binShares([], [])).toEqual([]);
  });
});
