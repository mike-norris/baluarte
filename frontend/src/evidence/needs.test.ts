import { describe, expect, it } from "vitest";

import { exportNeeds, lastQuarter } from "./needs";

describe("export needs", () => {
  it("takes the last full quarter, across a year end", () => {
    expect(lastQuarter("2026-12-17")).toEqual({
      since: "2026-07-01T00:00",
      until: "2026-10-01T00:00",
    });
    expect(lastQuarter("2027-02-03")).toEqual({
      since: "2026-10-01T00:00",
      until: "2027-01-01T00:00",
    });
  });

  it("offers filled-in exports", () => {
    expect(exportNeeds("2026-12-17").map((need) => need.label)).toContain("Exceptions in force");
  });
});
