/**
 * Client for reconciliation and finance exports (roadmap M17.5): a month's cost by person and by
 * project and epic over the same lines, and the same as a download.
 */

import { getJson } from "./client";

export interface Sums {
  lines: number;
  hours: string;
  amount: string;
  capex: string;
  opex: string;
  provisional: string;
  unpriced_hours: string;
}

export interface ReconGroup {
  key: string;
  label: string;
  totals: Sums;
  line_keys: string[];
}

export interface ReconLine {
  line_key: string;
  person_id: number;
  work_date: string;
  hours: string;
  reference: string | null;
  category: string | null;
  state: "actual" | "provisional" | "unpriced";
  reporting_amount: string | null;
  capex: string | null;
  opex: string | null;
  timesheet_id: number;
  timesheet_version: number;
  rate_id: number | null;
  exchange_rate_id: number | null;
  classification_id: number | null;
  policy_version_id: number | null;
}

export interface Reconciliation {
  month: string;
  source: "closed" | "calculated";
  close_id: number | null;
  reporting_currency: string | null;
  totals: Sums;
  by_person: ReconGroup[];
  by_work: ReconGroup[];
  difference: Record<string, string>;
  lines: ReconLine[];
  adjustments: { line_key: string; kind: string; amount_delta: string }[];
  outstanding: { person: string; period_start: string; period_end: string; state: string | null }[];
  missing: { person: string; period_start: string; period_end: string; short_minutes: number }[];
  pending_approvals: number;
}

export function getReconciliation(month: string, signal?: AbortSignal): Promise<Reconciliation> {
  return getJson("/api/v1/finance/reconciliation", { month }, signal);
}

export function exportUrl(month: string): string {
  return `/api/v1/finance/exports?${new URLSearchParams({ month }).toString()}`;
}
