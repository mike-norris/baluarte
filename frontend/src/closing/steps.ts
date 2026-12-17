import type { CostTotals } from "../api/costs";

export interface CloseStep {
  label: string;
  done: boolean;
  /** What is left, shown while the step is open. */
  detail: string;
  to?: string;
}

/** What a month needs before it closes cleanly, from its cost totals; `today` is YYYY-MM-DD. */
export function closeSteps(month: string, totals: CostTotals, today: string): CloseStep[] {
  return [
    {
      label: "The month has ended",
      done: month < today.slice(0, 7),
      detail: "Months close once they are over.",
    },
    {
      label: "Every hour has a rate",
      done: Number(totals.unpriced_hours) === 0,
      detail: `${totals.unpriced_hours} hours have no rate or exchange rate.`,
      to: "/rates",
    },
    {
      label: "Every cost is classified",
      done: Number(totals.provisional) === 0,
      detail: `${totals.provisional} is provisional until it is classified as CapEx or OpEx.`,
      to: "/classifications",
    },
  ];
}
