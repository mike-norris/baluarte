/**
 * Client for calendars (roadmap M16.2): the deployment-wide timesheet period, work schedules,
 * holiday calendars and leave types.
 */

import { ApiError, getJson } from "./client";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type PeriodKind = "weekly" | "monthly";

export interface DateRange {
  start: string;
  end: string;
}

export interface PeriodRow {
  id: number;
  kind: PeriodKind;
  week_starts_on: number | null;
  effective_from: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface Period {
  kind: PeriodKind;
  /** ISO weekday, 1 Monday to 7 Sunday; null for monthly. */
  week_starts_on: number | null;
  /** Null while the default, weekly from Monday, is in force. */
  effective_from: string | null;
  current: DateRange;
  next: DateRange;
  history: PeriodRow[];
}

export interface Schedule {
  id: number;
  name: string;
  /** Minutes Monday to Sunday. */
  minutes: number[];
  weekly_minutes: number;
  archived_at: string | null;
  created_by: Actor;
  created_at: string;
}

export interface Holiday {
  id: number;
  day: string;
  name: string;
  added_by: Actor;
  added_at: string;
}

export interface HolidayCalendar {
  id: number;
  name: string;
  archived_at: string | null;
  created_by: Actor;
  created_at: string;
  holidays: Holiday[];
}

export interface LeaveType {
  key: string;
  name: string;
  paid: boolean;
  archived_at: string | null;
}

export const weekdays = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
] as const;

/** A period setting in words, such as "Weekly from Monday". */
export function periodLabel(kind: PeriodKind, weekStartsOn: number | null): string {
  if (kind === "monthly") return "Monthly";
  return `Weekly from ${weekdays[(weekStartsOn ?? 1) - 1] ?? "Monday"}`;
}

/** Minutes as hours, such as "7.5 h". */
export function hoursOf(minutes: number): string {
  return `${String(Math.round((minutes / 60) * 100) / 100)} h`;
}

const BASE = "/api/v1/calendars";

async function send<T>(method: "POST" | "PATCH", path: string, body: unknown, csrf: string) {
  const result = await sendJson<T>(method, `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function getPeriod(signal?: AbortSignal, on?: string): Promise<Period> {
  return getJson(`${BASE}/period`, on ? { on } : undefined, signal);
}

export function setPeriod(
  kind: PeriodKind,
  weekStartsOn: number | null,
  effectiveFrom: string,
  reason: string,
  csrf: string,
): Promise<Period> {
  return send<Period>(
    "POST",
    "/period",
    {
      kind,
      week_starts_on: kind === "weekly" ? weekStartsOn : null,
      effective_from: effectiveFrom,
      reason: reason.trim() || null,
    },
    csrf,
  );
}

export function listSchedules(archived: boolean, signal?: AbortSignal): Promise<Schedule[]> {
  return getJson(`${BASE}/schedules`, { archived: String(archived) }, signal);
}

export function createSchedule(name: string, minutes: number[], csrf: string): Promise<Schedule> {
  return send<Schedule>("POST", "/schedules", { name, minutes }, csrf);
}

export function archiveSchedule(id: number, csrf: string): Promise<Schedule> {
  return send<Schedule>("POST", `/schedules/${String(id)}/archive`, {}, csrf);
}

export function listHolidayCalendars(
  archived: boolean,
  signal?: AbortSignal,
): Promise<HolidayCalendar[]> {
  return getJson(`${BASE}/holidays`, { archived: String(archived) }, signal);
}

export function createHolidayCalendar(name: string, csrf: string): Promise<HolidayCalendar> {
  return send<HolidayCalendar>("POST", "/holidays", { name }, csrf);
}

export function updateHolidayCalendar(
  id: number,
  body: { name?: string; archived?: boolean },
  csrf: string,
): Promise<HolidayCalendar> {
  return send<HolidayCalendar>("PATCH", `/holidays/${String(id)}`, body, csrf);
}

export function addHoliday(
  id: number,
  day: string,
  name: string,
  csrf: string,
): Promise<HolidayCalendar> {
  return send<HolidayCalendar>("POST", `/holidays/${String(id)}/days`, { day, name }, csrf);
}

export function removeHoliday(
  id: number,
  holidayId: number,
  csrf: string,
): Promise<HolidayCalendar> {
  return send<HolidayCalendar>(
    "POST",
    `/holidays/${String(id)}/days/${String(holidayId)}/remove`,
    {},
    csrf,
  );
}

export function listLeaveTypes(archived: boolean, signal?: AbortSignal): Promise<LeaveType[]> {
  return getJson(`${BASE}/leave-types`, { archived: String(archived) }, signal);
}

export function createLeaveType(
  key: string,
  name: string,
  paid: boolean,
  csrf: string,
): Promise<LeaveType> {
  return send<LeaveType>("POST", "/leave-types", { key, name, paid }, csrf);
}

export function updateLeaveType(
  key: string,
  body: { name?: string; paid?: boolean; archived?: boolean },
  csrf: string,
): Promise<LeaveType> {
  return send<LeaveType>("PATCH", `/leave-types/${encodeURIComponent(key)}`, body, csrf);
}
