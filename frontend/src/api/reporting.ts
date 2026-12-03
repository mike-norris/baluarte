/**
 * Client for reports (roadmap M19.2): hours and labor cost by any dimension, each figure with its
 * definition and coverage, drilling down to the lines it sums.
 */

import { ApiError, getJson } from "./client";
import { sendJson } from "./send";

export interface ReportDimension {
  key: string;
  label: string;
  description: string;
  /** Only readers who may see people can use it. */
  personal: boolean;
  /** A line can fall in several groups, so groups may add up to more than the total. */
  overlapping: boolean;
}

export interface ReportMeasure {
  key: string;
  label: string;
  unit: "hours" | "money" | "count";
  formula: string;
  money: boolean;
}

export interface ReportPreset {
  key: string;
  title: string;
  group_by: string[];
}

export interface ReportDefinition {
  key: string;
  title: string;
  description: string;
  dimensions: ReportDimension[];
  measures: ReportMeasure[];
  sources: string[];
  limitations: string[];
  presets: ReportPreset[];
}

export interface ReportCoverage {
  month: string;
  source: "closed" | "calculated" | "timesheets";
  lines: number;
  submitted: number;
  unpriced_lines: number;
}

export interface ReportKey {
  dimension: string;
  key: string;
  label: string;
}

export interface ReportCell {
  /** Money measures are null when withheld. */
  measures: Record<string, string | null>;
  people: number;
  lines: number;
  withheld: boolean;
}

export interface ReportResult {
  definition: ReportDefinition;
  since: string;
  until: string;
  months: string[];
  currency: string | null;
  group_by: string[];
  filters: Record<string, string>;
  coverage: ReportCoverage[];
  groups: { keys: ReportKey[]; figures: ReportCell }[];
  total: ReportCell;
}

export interface ReportLine {
  line_key: string | null;
  timesheet_line_id: number | null;
  work_date: string;
  person_id: number | null;
  person: string | null;
  hours: string;
  detail: Record<string, unknown>;
  /** Finance only: how the line was priced. */
  money?: Record<string, string | number | null>;
}

export interface ReportLines {
  filters: Record<string, string>;
  lines: ReportLine[];
  truncated: boolean;
}

export interface ReportQuery {
  since: string;
  until: string;
  groupBy?: string[];
  filters?: Record<string, string>;
}

function query(path: string, q: ReportQuery): string {
  const params = new URLSearchParams({ since: q.since, until: q.until });
  for (const dimension of q.groupBy ?? []) params.append("group_by", dimension);
  for (const [dimension, key] of Object.entries(q.filters ?? {})) {
    params.append("filter", `${dimension}:${key}`);
  }
  return `${path}?${params.toString()}`;
}

export function listReports(signal?: AbortSignal): Promise<ReportDefinition[]> {
  return getJson("/api/v1/reports", undefined, signal);
}

export function runReport(
  key: string,
  q: ReportQuery,
  signal?: AbortSignal,
): Promise<ReportResult> {
  return getJson(query(`/api/v1/reports/${key}`, q), undefined, signal);
}

export function reportLines(
  key: string,
  q: ReportQuery,
  signal?: AbortSignal,
): Promise<ReportLines> {
  return getJson(query(`/api/v1/reports/${key}/lines`, q), undefined, signal);
}

/** Where to download a report as a zip of CSV or of an .xlsx workbook, with its manifest. */
export function exportUrl(key: string, q: ReportQuery, format: "csv" | "xlsx"): string {
  return `${query(`/api/v1/reports/${key}/export`, q)}&format=${format}`;
}

export interface BudgetLine {
  kind: "department" | "cost_center" | "initiative";
  target_id: number;
  label: string;
  budget_id: number;
  version: number;
  start_month: string;
  end_month: string;
  /** A fiscal quarter or year when the period is one, else its months. */
  period: string;
  reason: string | null;
  budget_hours: string | null;
  budget_amount: string | null;
  currency: string | null;
  hours: string;
  /** Null when withheld. */
  actual: string | null;
  provisional: string | null;
  remaining_hours: string | null;
  remaining_amount: string | null;
  people: number;
  withheld: boolean;
}

export function listBudgets(
  since: string,
  until: string,
  signal?: AbortSignal,
): Promise<{ since: string; until: string; lines: BudgetLine[] }> {
  return getJson("/api/v1/reports/budgets", { since, until }, signal);
}

export interface NewBudget {
  org_unit_id: number;
  start_month: string;
  end_month: string;
  hours: string | null;
  amount: string | null;
  reason: string | null;
}

export async function setUnitBudget(body: NewBudget, csrf: string): Promise<unknown> {
  const result = await sendJson<unknown>("POST", "/api/v1/reports/budgets", body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}
