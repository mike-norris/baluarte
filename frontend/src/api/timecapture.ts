/**
 * Client for native time (roadmap M16.3): entries, the running timer and work categories.
 */

import { ApiError, getJson } from "./client";
import { sendJson } from "./send";

export interface WorkCategory {
  key: string;
  name: string;
  needs_work_item: boolean;
  is_leave: boolean;
  archived_at: string | null;
}

export interface Target {
  kind: "project" | "issue" | "merge_request" | "epic";
  /** A GitLab reference, such as group/project#12. */
  reference: string;
  title: string | null;
}

export interface TimeRecord {
  id: number;
  work_date: string;
  minutes: number;
  category: string;
  leave_type: string | null;
  target: Target | null;
  description: string | null;
  source: "manual" | "timer";
  timer_id: number | null;
  /** The timer ran more than a day and was stopped at the end of its first day. */
  flagged: boolean;
  created_at: string;
  updated_at: string;
}

export interface Records {
  person_id: number;
  start: string;
  end: string;
  minutes: number;
  items: TimeRecord[];
}

export interface Timer {
  id: number;
  started_at: string;
  category: string;
  target: Target | null;
  description: string | null;
}

export interface TimerState {
  timer: Timer | null;
  written: TimeRecord[];
}

export interface NewRecord {
  work_date: string;
  minutes: number;
  category: string;
  leave_type?: string | null;
  reference?: string | null;
  description?: string | null;
}

export interface NewTimer {
  category: string;
  reference?: string | null;
  description?: string | null;
}

const BASE = "/api/v1/time-capture";

async function send<T>(method: "POST" | "PUT", path: string, body: unknown, csrf: string) {
  const result = await sendJson<T>(method, `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

/** Minutes as hours and minutes, such as "1 h 30 min". */
export function duration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${String(rest)} min`;
  return rest === 0 ? `${String(hours)} h` : `${String(hours)} h ${String(rest)} min`;
}

/** "1:30", "90", "1.5h" or "45m" as minutes, or null. */
export function parseDuration(text: string): number | null {
  const value = text.trim().toLowerCase();
  const clock = /^(\d+):([0-5]\d)$/.exec(value);
  if (clock) return Number(clock[1]) * 60 + Number(clock[2]);
  const hours = /^(\d+(?:\.\d+)?)\s*h$/.exec(value);
  if (hours) return Math.round(Number(hours[1]) * 60);
  const minutes = /^(\d+)\s*(?:m|min)?$/.exec(value);
  if (minutes) return Number(minutes[1]);
  return null;
}

export function listCategories(signal?: AbortSignal, archived = false): Promise<WorkCategory[]> {
  return getJson(`${BASE}/categories`, archived ? { archived: "true" } : undefined, signal);
}

export function listRecords(
  start: string | null,
  end: string | null,
  signal?: AbortSignal,
): Promise<Records> {
  return getJson(`${BASE}/records`, start && end ? { start, end } : undefined, signal);
}

export function createRecord(body: NewRecord, csrf: string): Promise<TimeRecord> {
  return send<TimeRecord>("POST", "/records", body, csrf);
}

export function updateRecord(id: number, body: NewRecord, csrf: string): Promise<TimeRecord> {
  return send<TimeRecord>("PUT", `/records/${String(id)}`, body, csrf);
}

export function removeRecord(id: number, csrf: string): Promise<TimeRecord> {
  return send<TimeRecord>("POST", `/records/${String(id)}/remove`, {}, csrf);
}

export function getTimer(signal?: AbortSignal): Promise<TimerState> {
  return getJson(`${BASE}/timer`, undefined, signal);
}

export function startTimer(body: NewTimer, csrf: string): Promise<TimerState> {
  return send<TimerState>("POST", "/timer/start", body, csrf);
}

export function stopTimer(discard: boolean, csrf: string): Promise<TimerState> {
  return send<TimerState>("POST", discard ? "/timer/discard" : "/timer/stop", {}, csrf);
}

export type TimesheetState = "open" | "submitted" | "approved" | "rejected" | "superseded";

export interface SheetLine {
  kind: "native" | "imported";
  source_id: number;
  work_date: string;
  minutes: number;
  rounded_minutes: number;
  category: string | null;
  leave_type: string | null;
  target_kind: string | null;
  reference: string | null;
  description: string | null;
}

export interface SheetDifference {
  change: "added" | "removed" | "changed";
  before: SheetLine | null;
  after: SheetLine | null;
}

export interface SheetVersion {
  id: number;
  version: number;
  state: TimesheetState;
  corrects_id: number | null;
  correction_reason: string | null;
  round_minutes: number | null;
  minutes: number | null;
  digest: string | null;
  submitted_at: string | null;
  decided_at: string | null;
  decided_as: "primary" | "backup" | "administrator" | null;
  decision_reason: string | null;
}

export interface SheetDecision {
  timesheet_id: number;
  version: number;
  action: "submitted" | "approved" | "rejected" | "correction_opened";
  by: { actor: string; user_id: number | null; display_name: string | null };
  acting_as: string | null;
  reason: string | null;
  digest: string | null;
  decided_at: string;
}

export interface TimesheetView {
  person_id: number;
  person: string;
  period_start: string;
  period_end: string;
  current: SheetVersion | null;
  versions: SheetVersion[];
  /** The version whose lines are listed: the current one unless another was asked for. */
  shown: SheetVersion | null;
  lines: SheetLine[];
  minutes: number;
  rounded_minutes: number;
  expected_minutes: number;
  differences: SheetDifference[];
  /** What the shown version changed in the version it corrects, kept after approval. */
  corrections: SheetDifference[];
  decisions: SheetDecision[];
  can_submit: boolean;
  can_correct: boolean;
  can_decide_as: "primary" | "backup" | "administrator" | null;
}

export interface QueueItem {
  id: number;
  person_id: number;
  person: string;
  period_start: string;
  period_end: string;
  version: number;
  corrects_id: number | null;
  minutes: number | null;
  submitted_at: string | null;
}

export const stateLabels: Record<TimesheetState, string> = {
  open: "Open",
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Rejected",
  superseded: "Superseded",
};

const SHEETS = `${BASE}/timesheets`;

export function getTimesheet(
  on: string,
  personId: number | null,
  signal?: AbortSignal,
  version?: number,
): Promise<TimesheetView> {
  const params: Record<string, string> = { on };
  if (personId !== null) params.person_id = String(personId);
  if (version !== undefined) params.version = String(version);
  return getJson(SHEETS, params, signal);
}

export function getTimesheetQueue(signal?: AbortSignal): Promise<QueueItem[]> {
  return getJson(`${SHEETS}/queue`, undefined, signal);
}

export function submitTimesheet(on: string, csrf: string): Promise<TimesheetView> {
  return send<TimesheetView>("POST", "/timesheets/submit", { on }, csrf);
}

export function decideTimesheet(
  id: number,
  decision: "approve" | "reject" | "correct",
  reason: string,
  csrf: string,
): Promise<TimesheetView> {
  return send<TimesheetView>(
    "POST",
    `/timesheets/${String(id)}/${decision}`,
    { reason: reason.trim() || null },
    csrf,
  );
}

export interface PeriodStatus {
  person_id: number;
  person: string;
  period_start: string;
  period_end: string;
  state: TimesheetState | null;
  timesheet_id: number | null;
  expected_minutes: number;
  leave_minutes: number;
  worked_minutes: number;
  short_minutes: number;
  missing: boolean;
}

export interface UnallocatedEntry {
  record_id: number;
  person_id: number;
  person: string;
  work_date: string;
  minutes: number;
  category: string;
}

export interface UnattributedLogs {
  connection_id: number;
  connection: string;
  username: string;
  time_entries: number;
  minutes: number;
  last_spent_on: string;
}

/** Missing timesheets, time short of schedule and unallocated time (M16.5). */
export interface MissingTime {
  since: string;
  until: string;
  grace_days: number;
  periods: PeriodStatus[];
  unallocated: UnallocatedEntry[];
  unattributed: UnattributedLogs[];
}

export function getMissingTime(signal?: AbortSignal): Promise<MissingTime> {
  return getJson(`${SHEETS}/missing`, undefined, signal);
}
