import { fmtDate, fmtMoney, fmtNum, fmtP, fmtPct, fmtPp, fmtRelative, fmtStat, median, plural } from "./format";

describe("number formatting", () => {
  it("renders missing values as an em dash, never as zero", () => {
    for (const fmt of [fmtPct, fmtNum, fmtMoney, fmtPp, fmtRelative, fmtStat, fmtP]) {
      expect(fmt(null)).toBe("—");
      expect(fmt(undefined)).toBe("—");
      expect(fmt(Number.NaN)).toBe("—");
    }
  });

  it("formats percentages, money and counts", () => {
    expect(fmtPct(11.456)).toBe("11.5%");
    expect(fmtPct(11.456, 0)).toBe("11%");
    expect(fmtMoney(12393.4)).toBe("$12,393");
    expect(fmtNum(185529)).toBe("185,529");
    expect(fmtNum(2.0461, 2)).toBe("2.05");
  });

  it("signs differences with a true minus and ± for zero", () => {
    expect(fmtPp(0.8)).toBe("+0.8 pp");
    expect(fmtPp(-1.25)).toBe("−1.3 pp");
    expect(fmtRelative(0)).toBe("±0.0%");
    expect(fmtRelative(-1.3)).toBe("−1.3%");
  });

  it("chooses precision by magnitude for mixed-scale statistics", () => {
    expect(fmtStat(0)).toBe("0");
    expect(fmtStat(-0.0001)).toBe("0.000");
    expect(fmtStat(1.005)).toBe("1.01");
    expect(fmtStat(0.98712)).toBe("0.987");
    expect(fmtStat(2.0461)).toBe("2.05");
    expect(fmtStat(12.34)).toBe("12.3");
    expect(fmtStat(13842.01)).toBe("13,842");
  });

  it("floors p-values instead of printing false precision", () => {
    expect(fmtP(1.6e-71)).toBe("<0.001");
    expect(fmtP(0.0421)).toBe("0.042");
  });
});

describe("dates", () => {
  it("formats ISO dates and timestamps in UTC with three-letter months", () => {
    expect(fmtDate("2026-09-10")).toBe("10 Sep 2026");
    // A late-evening download belongs to that day where the reader is, even if UTC has moved on.
    expect(fmtDate(new Date(2026, 9, 16, 22, 48).toISOString())).toBe("16 Oct 2026");
    // The registry often gives only a month or a year; no day may be invented.
    expect(fmtDate("2027-12")).toBe("Dec 2027");
    expect(fmtDate("2026")).toBe("2026");
    expect(fmtDate(null)).toBe("—");
  });
});

describe("helpers", () => {
  it("computes medians ignoring non-finite values", () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 3, 2])).toBe(2.5);
    expect(median([1, Number.NaN, 3])).toBe(2);
    expect(Number.isNaN(median([]))).toBe(true);
  });

  it("pluralizes with thousands separators", () => {
    expect(plural(1, "study", "studies")).toBe("1 study");
    expect(plural(1121, "study", "studies")).toBe("1,121 studies");
  });
});
