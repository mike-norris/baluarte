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
