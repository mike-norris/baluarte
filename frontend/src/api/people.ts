/**
 * Client for people: the people whose time is recorded, their provider links, their source of
 * record for issue time, and their time approvers. Administrators keep them.
 */

import { ApiError, getJson } from "./client";
import type { OrgAssignment, OrgKind, OrgUnitRef } from "./organization";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type TimeSource = "provider" | "baluarte";
export type ApproverRole = "primary" | "backup";

export interface UserRef {
  user_id: number;
  display_name: string | null;
  email: string | null;
  username: string | null;
}

export interface Identity {
  id: number;
  connection_id: number;
  connection: string;
  provider: string;
  username: string;
  confirmed_by: Actor;
  confirmed_at: string;
  ended_by: Actor | null;
  ended_at: string | null;
}

export interface SourceRecord {
  id: number;
  source: TimeSource;
  effective_from: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface Approver {
  id: number;
  role: ApproverRole;
  approver: UserRef;
  assigned_by: Actor;
  assigned_at: string;
  ended_by: Actor | null;
  ended_at: string | null;
}

export interface Assignment {
  id: number;
  /** The schedule or holiday calendar; null when the person follows no calendar from the date. */
  target_id: number | null;
  name: string | null;
  effective_from: string;
  set_by: Actor;
  set_at: string;
}

export interface PersonRecord {
  id: number;
  display_name: string;
  time_zone: string;
  active: boolean;
  user: UserRef | null;
  /** The source of record for issue time today, in the person's time zone. */
  source: TimeSource;
  identities: Identity[];
  sources: SourceRecord[];
  approvers: Approver[];
  /** The work schedule and holiday calendar today, and their history. */
  schedule: Assignment | null;
  calendar: Assignment | null;
  schedules: Assignment[];
  calendars: Assignment[];
  /** The department and cost center today, and their history. */
  department: OrgUnitRef | null;
  cost_center: OrgUnitRef | null;
  organization: OrgAssignment[];
  created_by: Actor;
  created_at: string;
  updated_at: string;
}

export interface SignInSuggestion {
  user: UserRef;
  connection_id: number;
  connection: string;
  username: string;
  time_entries: number;
}

export interface Unattributed {
  connection_id: number;
  connection: string;
  username: string;
  user_name: string | null;
  time_entries: number;
  seconds: number;
  last_spent_at: string;
}

export interface Suggestions {
  sign_ins: SignInSuggestion[];
  unattributed: Unattributed[];
}

export interface NewPerson {
  display_name: string;
  time_zone: string;
  user_id: number | null;
}

export interface PersonChange {
  display_name?: string;
  time_zone?: string;
  user_id?: number | null;
  active?: boolean;
}

export const sourceLabels: Record<TimeSource, string> = {
  provider: "Provider (time logged in GitLab)",
  baluarte: "Baluarte (entries and timers)",
};

export const roleLabels: Record<ApproverRole, string> = { primary: "Approver", backup: "Backup" };

/** The name to show for a user reference. */
export function userRefName(user: UserRef): string {
  return user.display_name ?? user.email ?? user.username ?? `User ${String(user.user_id)}`;
}

/** The IANA time zones the browser knows, or UTC alone. */
export function timeZones(): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
  const found = intl.supportedValuesOf ? intl.supportedValuesOf("timeZone") : [];
  return found.includes("UTC") ? found : ["UTC", ...found];
}

export function listPeople(
  state: "active" | "all",
  signal?: AbortSignal,
): Promise<{ items: PersonRecord[] }> {
  return getJson("/api/v1/people", { state }, signal);
}

export function getSuggestions(signal?: AbortSignal): Promise<Suggestions> {
  return getJson("/api/v1/people/suggestions", undefined, signal);
}

async function send(
  method: "POST" | "PATCH",
  path: string,
  body: unknown,
  csrf: string,
): Promise<PersonRecord> {
  const result = await sendJson<PersonRecord>(method, `/api/v1/people${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function createPerson(body: NewPerson, csrf: string): Promise<PersonRecord> {
  return send("POST", "", body, csrf);
}

export function updatePerson(id: number, body: PersonChange, csrf: string): Promise<PersonRecord> {
  return send("PATCH", `/${String(id)}`, body, csrf);
}

export function linkIdentity(
  id: number,
  connectionId: number,
  username: string,
  csrf: string,
): Promise<PersonRecord> {
  return send("POST", `/${String(id)}/identities`, { connection_id: connectionId, username }, csrf);
}

export function endIdentity(id: number, identityId: number, csrf: string): Promise<PersonRecord> {
  return send("POST", `/${String(id)}/identities/${String(identityId)}/end`, {}, csrf);
}

export function setSource(
  id: number,
  source: TimeSource,
  effectiveFrom: string,
  reason: string,
  csrf: string,
): Promise<PersonRecord> {
  return send(
    "POST",
    `/${String(id)}/sources`,
    { source, effective_from: effectiveFrom, reason: reason.trim() || null },
    csrf,
  );
}

export function assignApprover(
  id: number,
  userId: number,
  role: ApproverRole,
  csrf: string,
): Promise<PersonRecord> {
  return send("POST", `/${String(id)}/approvers`, { user_id: userId, role }, csrf);
}

export function endApprover(id: number, approverId: number, csrf: string): Promise<PersonRecord> {
  return send("POST", `/${String(id)}/approvers/${String(approverId)}/end`, {}, csrf);
}

export function assignSchedule(
  id: number,
  scheduleId: number,
  effectiveFrom: string,
  csrf: string,
): Promise<PersonRecord> {
  return send(
    "POST",
    `/${String(id)}/schedules`,
    { schedule_id: scheduleId, effective_from: effectiveFrom },
    csrf,
  );
}

export function assignCalendar(
  id: number,
  calendarId: number | null,
  effectiveFrom: string,
  csrf: string,
): Promise<PersonRecord> {
  return send(
    "POST",
    `/${String(id)}/calendars`,
    { calendar_id: calendarId, effective_from: effectiveFrom },
    csrf,
  );
}

export function assignOrganization(
  id: number,
  kind: OrgKind,
  unitId: number | null,
  effectiveFrom: string,
  reason: string,
  csrf: string,
): Promise<PersonRecord> {
  return send(
    "POST",
    `/${String(id)}/organization`,
    {
      kind,
      org_unit_id: unitId,
      effective_from: effectiveFrom,
      reason: reason.trim() || null,
    },
    csrf,
  );
}

export interface ExpectedDay {
  day: string;
  schedule_id: number | null;
  scheduled_minutes: number;
  holiday: string | null;
  expected_minutes: number;
}

export interface Expected {
  person_id: number;
  start: string;
  end: string;
  expected_minutes: number;
  days: ExpectedDay[];
}

export interface Me {
  person: PersonRecord | null;
  approves: number[];
}

export function getMe(signal?: AbortSignal): Promise<Me> {
  return getJson("/api/v1/people/me", undefined, signal);
}

/** Expected time per day: your own, or a person you approve (or anyone, for administrators). */
export function getMyExpected(
  start: string,
  end: string,
  signal?: AbortSignal,
  personId?: number | null,
): Promise<Expected> {
  const who = personId ? String(personId) : "me";
  return getJson(`/api/v1/people/${who}/expected`, { start, end }, signal);
}
