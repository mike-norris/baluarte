/**
 * DORA performance bands for the four delivery metrics, so a figure says whether it is good.
 * Thresholds follow the DORA research's published clusters; they are a guide, not a target.
 */
export type Band = "elite" | "high" | "medium" | "low";

export const bandLabels: Record<Band, string> = {
  elite: "Elite",
  high: "High",
  medium: "Medium",
  low: "Low",
};

interface Limits {
  better: "higher" | "lower";
  elite: number;
  high: number;
  medium: number;
}

/** Limits for elite, high and medium; anything past medium is low. */
const LIMITS: Record<string, Limits> = {
  // Deployments per week: on demand, daily to weekly, weekly to monthly.
  deployment_frequency: { better: "higher", elite: 7, high: 1, medium: 0.25 },
  // Hours: under a day, a week, a month.
  lead_time: { better: "lower", elite: 24, high: 168, medium: 730 },
  // Percent of deployments causing a failure.
  change_failure_rate: { better: "lower", elite: 5, high: 10, medium: 15 },
  // Hours: under an hour, a day, a week.
  time_to_restore: { better: "lower", elite: 1, high: 24, medium: 168 },
};

export function band(key: string, value: number | null): Band | null {
  const limits = LIMITS[key];
  if (!limits || value === null) return null;
  const meets = (limit: number) => (limits.better === "higher" ? value >= limit : value <= limit);
  if (meets(limits.elite)) return "elite";
  if (meets(limits.high)) return "high";
  if (meets(limits.medium)) return "medium";
  return "low";
}
