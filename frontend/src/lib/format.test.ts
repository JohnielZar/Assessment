import { fmtDuration, fmtNum, fmtPct, masteryTone, titleCase } from "./format";

describe("number formatting", () => {
  it("keeps zeros of whole numbers and trims only fractional zeros", () => {
    expect(fmtNum(100, 0)).toBe("100");
    expect(fmtNum(20)).toBe("20");
    expect(fmtNum(10.5)).toBe("10.5");
    expect(fmtNum(2.5)).toBe("2.5");
    expect(fmtNum(3)).toBe("3");
    expect(fmtNum(0)).toBe("0");
    expect(fmtNum(-0.25)).toBe("-0.25");
    expect(fmtNum(0.333333, 3)).toBe("0.333");
    expect(fmtNum(null)).toBe("-");
  });
  it("formats percentages and durations", () => {
    expect(fmtPct(75)).toBe("75.0%");
    expect(fmtPct(undefined)).toBe("-");
    expect(fmtDuration(null)).toBe("No time limit");
  });
  it("labels mastery without color alone", () => {
    expect(masteryTone("Mastered")).toBe("green");
    expect(masteryTone("Needs additional support")).toBe("orange");
    expect(titleCase("multiple_choice")).toBe("Multiple Choice");
  });
});
