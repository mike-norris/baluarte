/**
 * Client for organization and fiscal dimensions (roadmap M19.1): departments and cost centers
 * kept by administrators and set on people from dates, and the month the fiscal year starts in,
 * set by finance.
 */

import { ApiError, getJson } from "./client";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type OrgKind = "department" | "cost_center";

export const kindLabels: Record<OrgKind, string> = {
  department: "Department",
  cost_center: "Cost center",
};

export interface OrgUnitRef {
  id: number;
  kind: OrgKind;
  code: string;
  name: string;
  archived: boolean;
}

export interface OrgAssignment {
  id: number;
  kind: OrgKind;
  /** None: no department or cost center from this date. */
  unit: OrgUnitRef | null;
  effective_from: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface OrgUnit {
  id: number;
  kind: OrgKind;
  code: string;
  name: string;
  created_by: Actor;
  created_at: string;
  archived_by: Actor | null;
  archived_at: string | null;
}

export interface FiscalChange {
  id: number;
  start_month: number;
  effective_from: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface FiscalPeriod {
  month: string;
  year: number;
  year_label: string;
  year_start: string;
  year_end: string;
  quarter: number;
  quarter_label: string;
  quarter_start: string;
  quarter_end: string;
  /** Shorter than twelve months: cut short by a change of start month. */
  short: boolean;
}

export interface FiscalCalendar {
  start_month: number;
  period: FiscalPeriod;
  history: FiscalChange[];
}

export const monthNames = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

export function unitLabel(unit: OrgUnitRef | OrgUnit): string {
  return `${unit.code} · ${unit.name}`;
}

async function send<T>(method: "POST" | "PATCH", path: string, body: unknown, csrf: string) {
  const result = await sendJson<T>(method, `/api/v1/organization${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function listUnits(
  state: "active" | "all",
  signal?: AbortSignal,
): Promise<{ items: OrgUnit[] }> {
  return getJson("/api/v1/organization/units", { state }, signal);
}

export function createUnit(
  body: { kind: OrgKind; code: string; name: string },
  csrf: string,
): Promise<OrgUnit> {
  return send("POST", "/units", body, csrf);
}

export function renameUnit(id: number, name: string, csrf: string): Promise<OrgUnit> {
  return send("PATCH", `/units/${String(id)}`, { name }, csrf);
}

export function archiveUnit(id: number, csrf: string): Promise<OrgUnit> {
  return send("POST", `/units/${String(id)}/archive`, {}, csrf);
}

export function getFiscalCalendar(month?: string, signal?: AbortSignal): Promise<FiscalCalendar> {
  return getJson("/api/v1/organization/fiscal-calendar", month ? { month } : undefined, signal);
}

export function setFiscalCalendar(
  body: { start_month: number; effective_from: string; reason: string | null },
  csrf: string,
): Promise<FiscalCalendar> {
  return send("POST", "/fiscal-calendar", body, csrf);
}
