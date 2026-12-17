import { describe, expect, it } from "vitest";

import { band } from "./bands";

describe("DORA bands", () => {
  it("rates higher deployment frequency as better", () => {
    expect(band("deployment_frequency", 10)).toBe("elite");
    expect(band("deployment_frequency", 1.25)).toBe("high");
    expect(band("deployment_frequency", 0.5)).toBe("medium");
    expect(band("deployment_frequency", 0.1)).toBe("low");
  });

  it("rates shorter lead and restore times and fewer failures as better", () => {
    expect(band("lead_time", 20)).toBe("elite");
    expect(band("lead_time", 50.4)).toBe("high");
    expect(band("time_to_restore", 24)).toBe("high");
    expect(band("change_failure_rate", 6.7)).toBe("high");
    expect(band("change_failure_rate", 40)).toBe("low");
  });

  it("leaves other metrics and missing values unrated", () => {
    expect(band("review_coverage", 80)).toBeNull();
    expect(band("lead_time", null)).toBeNull();
  });
});
