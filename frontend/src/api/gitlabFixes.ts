import { ApiError, getJson } from "./client";
import { sendJson } from "./send";

/** The "Fix in GitLab" list (docs/TIME_CAPTURE.md, M29.4). */
export type FixKind = "missing_time" | "correction" | "label";
export type FixState = "open" | "checking" | "reopened";

export interface Fix {
  key: string;
  kind: FixKind;
  title: string;
  state: FixState;
  reference: string | null;
  url: string | null;
  work_date: string | null;
  period_start: string | null;
  period_end: string | null;
  minutes: number;
  shown_minutes: number | null;
  short_days: string[];
  labels: string[];
  reason: string | null;
  note: string | null;
  requested_by: string | null;
  correction_id: number | null;
  marked_at: string | null;
  settled_at: string | null;
}

export interface Fixes {
  person_id: number;
  person: string;
  /** Whether the signed-in user is the person, who alone marks items done. */
  own: boolean;
  items: Fix[];
}

export interface NewCorrection {
  reference: string;
  work_date: string;
  minutes: number;
  note: string;
}

export interface PersonFixes {
  person_id: number;
  person: string;
  states: Partial<Record<FixState, number>>;
  kinds: Partial<Record<FixKind, number>>;
}

const BASE = "/api/v1/time-capture";

async function send(path: string, body: unknown, csrf: string): Promise<Fixes> {
  const result = await sendJson<Fixes>("POST", `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

function forPerson(personId: number | null | undefined): string {
  return personId ? `?person_id=${String(personId)}` : "";
}

export function getFixes(signal?: AbortSignal, personId?: number | null): Promise<Fixes> {
  return getJson(`${BASE}/gitlab-fixes`, personId ? { person_id: String(personId) } : {}, signal);
}

export function markDone(key: string, csrf: string): Promise<Fixes> {
  return send("/gitlab-fixes/done", { key }, csrf);
}

export function requestCorrection(
  personId: number,
  body: NewCorrection,
  csrf: string,
): Promise<Fixes> {
  return send(`/gitlab-corrections${forPerson(personId)}`, body, csrf);
}

export function withdrawCorrection(id: number, personId: number, csrf: string): Promise<Fixes> {
  return send(`/gitlab-corrections/${String(id)}/withdraw${forPerson(personId)}`, {}, csrf);
}

export async function getTeamFixes(signal?: AbortSignal): Promise<PersonFixes[]> {
  const body = await getJson<{ people: PersonFixes[] }>(
    `${BASE}/gitlab-fixes/team`,
    undefined,
    signal,
  );
  return body.people;
}
