import { describe, expect, it } from "vitest";

import type { PersonMonth } from "../api/portfolio";
import { cellClass, load, monthsFrom } from "./HeatMap";

const person = (capacity: number, planned: number) =>
  ({ capacity_minutes: capacity, planned_minutes: planned }) as PersonMonth;

describe("capacity heat map", () => {
  it("counts months across a year end", () => {
    expect(monthsFrom("2026-11", 4)).toEqual(["2026-11", "2026-12", "2027-01", "2027-02"]);
  });

  it("reads planned hours as a share of capacity", () => {
    expect(load(person(6000, 3000))).toBe(50);
    expect(load(person(0, 600))).toBeNull();
    expect(load(undefined)).toBeNull();
  });

  it("gives over-allocation one colour", () => {
    expect(cellClass(120)).toContain("bg-danger");
    expect(cellClass(90)).toContain("bg-success");
    expect(cellClass(10)).toBe("");
    expect(cellClass(null)).toBe("text-secondary");
  });
});
