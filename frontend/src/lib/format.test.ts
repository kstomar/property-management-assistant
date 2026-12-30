import { describe, expect, it } from "vitest";
import { errorText } from "./api";
import { addDays, addMonths, axisTicks, day, monthGrid, nightsBetween } from "./format";

describe("dates", () => {
  it("crosses month, year and leap day boundaries", () => {
    expect(addDays("2028-02-28", 2)).toBe("2028-03-01");
    expect(addDays("2027-01-01", -1)).toBe("2026-12-31");
    expect(addMonths("2026-12-31", 1)).toBe("2027-01-01");
    expect(nightsBetween("2027-03-27", "2027-03-29")).toBe(2);
  });
  it("shows the stored day in any time zone", () => {
    expect(day("2027-03-01")).toBe("1 Mar 2027");
  });
  it("builds whole weeks that start on Monday", () => {
    const grid = monthGrid("2027-02-10");
    expect(grid[0]).toBe("2027-02-01");
    expect(grid).toHaveLength(28);
    expect(monthGrid("2027-08-01")).toHaveLength(42);
  });
});

describe("axisTicks", () => {
  it("covers the largest value with clean steps", () => {
    expect(axisTicks(3890)).toEqual([0, 1000, 2000, 3000, 4000]);
    expect(axisTicks(0)).toEqual([0, 1]);
  });
});

describe("errorText", () => {
  it("names the field in a validation problem", () => {
    expect(errorText([{ loc: ["body", "check_in"], msg: "Value error, Too early" }])).toBe("check in: Too early");
    expect(errorText("Dates overlap")).toBe("Dates overlap");
  });
});
