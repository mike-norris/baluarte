/**
 * Client for labor cost (roadmap M17.3): approved time priced at the rate in force and split by
 * the classification that applies. Amounts arrive as decimal strings and are shown as given.
 */

import { getJson } from "./client";
import type { Phase, Treatment } from "./classifications";

export type CostState = "actual" | "provisional" | "unpriced";
export type UnpricedReason = "no_rate" | "no_reporting_currency" | "no_exchange_rate";

export interface CostTotals {
  lines: number;
  hours: string;
  unpriced_hours: string;
  actual: string;
  capex: string;
  opex: string;
  provisional: string;
  unpriced_reasons: Partial<Record<UnpricedReason, number>>;
}

export interface CostLine {
  line_id: number;
  timesheet_id: number;
  timesheet_version: number;
  line_digest: string;
  person_id: number;
  work_date: string;
  minutes: number;
  hours: string;
  category: string | null;
  reference: string | null;
  state: CostState;
  reason: UnpricedReason | null;
  rate_id: number | null;
  rate_kind: string | null;
  hourly_amount: string | null;
  rate_currency: string | null;
  loaded_factor: string | null;
  amount: string | null;
  exchange_rate_id: number | null;
  exchange_rate: string | null;
  reporting_amount: string | null;
  classification: Treatment | null;
  capex_percent: number;
  classified_by: "always_opex" | "phase" | "issue" | "epic" | "project" | "category" | null;
  classification_id: number | null;
  policy_version_id: number | null;
  phase: Phase | null;
  capex: string | null;
  opex: string | null;
}

export interface Costs {
  since: string;
  until: string;
  reporting_currency: string | null;
  // Months up to this day are closed (M17.4).
  closed_through: string | null;
  leave_hours: string;
  totals: CostTotals;
  people: { person_id: number; person: string; totals: CostTotals }[];
  lines: CostLine[];
}

export const REASONS: Record<UnpricedReason, string> = {
  no_rate: "no rate for the person that day",
  no_reporting_currency: "no reporting currency",
  no_exchange_rate: "no exchange rate for the rate's currency",
};

export function getCosts(since: string, until: string, signal?: AbortSignal): Promise<Costs> {
  return getJson("/api/v1/finance/costs", { since, until }, signal);
}

/** The first and last day of the month holding ``day`` (YYYY-MM-DD). */
export function monthOf(day: string): { since: string; until: string } {
  const [year, month] = day.split("-").map(Number);
  const last = new Date(Date.UTC(year ?? 1970, month ?? 1, 0)).getUTCDate();
  const prefix = day.slice(0, 7);
  return { since: `${prefix}-01`, until: `${prefix}-${String(last).padStart(2, "0")}` };
}
