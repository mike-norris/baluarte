import { describe, expect, it } from "vitest";

import type { CostTotals } from "../api/costs";
import { closeSteps } from "./steps";

const totals: CostTotals = {
  lines: 1,
  hours: "8",
  unpriced_hours: "0",
  actual: "100.00",
  capex: "60.00",
  opex: "40.00",
  provisional: "0",
  unpriced_reasons: {},
};

describe("close steps", () => {
  it("is ready once the month is over, priced and classified", () => {
    expect(closeSteps("2026-11", totals, "2026-12-17").every((step) => step.done)).toBe(true);
  });

  it("keeps the current month and provisional cost open", () => {
    const steps = closeSteps("2026-12", { ...totals, provisional: "25.00" }, "2026-12-17");
    expect(steps.filter((step) => !step.done).map((step) => step.label)).toEqual([
      "The month has ended",
      "Every cost is classified",
    ]);
  });
});
