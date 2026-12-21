/**
 * Client for native time: entries, the running timer and work categories.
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
  /** Who last entered or changed it, when not the person: their approver or an administrator. */
  changed_by: string | null;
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

/** Minutes in each unit a time can be written in, as GitLab counts them: a day is 8 h, a week 5 days. */
const UNIT_MINUTES: Record<string, number> = { m: 1, min: 1, h: 60, d: 8 * 60, w: 5 * 8 * 60 };

/** The most one entry may hold: it covers one day. */
export const MAX_ENTRY_MINUTES = 24 * 60;

/**
 * A time written with its unit ("45m", "1.5h", "1h 30m", "1d", "1w") or as hours and minutes
 * ("1:30"), as minutes; null for anything else. A bare number is refused: "8" could be minutes
 * or hours.
 */
export function parseDuration(text: string): number | null {
  const value = text.trim().toLowerCase();
  const clock = /^(\d+):([0-5]\d)$/.exec(value);
  if (clock) return Number(clock[1]) * 60 + Number(clock[2]);
  const parts = /^(?:\d+(?:\.\d+)?\s*(?:min|m|h|d|w)\s*)+$/.test(value)
    ? [...value.matchAll(/(\d+(?:\.\d+)?)\s*(min|m|h|d|w)/g)]
    : [];
  if (parts.length === 0) return null;
  const units = parts.map((part) => (part[2] === "min" ? "m" : part[2]));
  if (new Set(units).size !== units.length) return null;
  const minutes = Math.round(
    parts.reduce((sum, part) => sum + Number(part[1]) * (UNIT_MINUTES[part[2] ?? ""] ?? 0), 0),
  );
  return minutes > 0 ? minutes : null;
}

/** Why a written time cannot be recorded as one entry, or null when it can. */
export function durationProblem(text: string): string | null {
  const value = text.trim();
  if (!value) return "Enter the time.";
  if (/^\d+(?:\.\d+)?$/.test(value))
    return `Add a unit: ${value}h for hours or ${value}m for minutes.`;
  const minutes = parseDuration(value);
  if (minutes === null) return "Write the time with a unit, such as 45m, 1.5h, 1h 30m or 1d.";
  if (minutes > MAX_ENTRY_MINUTES) return "One entry covers one day: at most 24h.";
  return null;
}

export function listCategories(signal?: AbortSignal, archived = false): Promise<WorkCategory[]> {
  return getJson(`${BASE}/categories`, archived ? { archived: "true" } : undefined, signal);
}

/** `?person_id=` for someone else's time, written on their behalf; nothing for your own. */
function forPerson(personId: number | null | undefined): string {
  return personId ? `?person_id=${String(personId)}` : "";
}

export function listRecords(
  start: string | null,
  end: string | null,
  signal?: AbortSignal,
  personId?: number | null,
): Promise<Records> {
  const params: Record<string, string> = start && end ? { start, end } : {};
  if (personId) params.person_id = String(personId);
  return getJson(`${BASE}/records`, params, signal);
}

export function createRecord(
  body: NewRecord,
  csrf: string,
  personId?: number | null,
): Promise<TimeRecord> {
  return send<TimeRecord>("POST", `/records${forPerson(personId)}`, body, csrf);
}

export function removeRecord(
  id: number,
  csrf: string,
  personId?: number | null,
): Promise<TimeRecord> {
  return send<TimeRecord>("POST", `/records/${String(id)}/remove${forPerson(personId)}`, {}, csrf);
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
  decided_as: DecidedAs | null;
  decision_reason: string | null;
}

/** "self": an approver, manager or administrator deciding their own timesheet. */
export type DecidedAs = "primary" | "backup" | "administrator" | "self";

export interface SheetDecision {
  timesheet_id: number;
  version: number;
  action: "submitted" | "approved" | "rejected" | "correction_opened";
  by: { actor: string; user_id: number | null; display_name: string | null };
  acting_as: string | null;
  reason: string | null;
  digest: string | null;
  /** An approval by someone who also entered, changed or removed the person's entries. */
  changed_by_decider: boolean;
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
  /** Others (approvers, administrators) who entered, changed or removed entries in the period. */
  changed_by: string[];
  can_submit: boolean;
  can_correct: boolean;
  can_decide_as: DecidedAs | null;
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
  changed_by: string[];
  /** The caller's own timesheet, decided as themselves. */
  own: boolean;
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

export function submitTimesheet(
  on: string,
  csrf: string,
  personId?: number | null,
): Promise<TimesheetView> {
  return send<TimesheetView>("POST", `/timesheets/submit${forPerson(personId)}`, { on }, csrf);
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

/** Missing timesheets, time short of schedule and unallocated time. */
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
