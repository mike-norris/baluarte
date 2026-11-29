/** Finding owners and deadlines (docs/EVIDENCE_MANAGEMENT.md, M15.5). */

import { ApiError, getJson } from "./client";
import type { FindingDetail, UserRef } from "./evaluations";
import { sendJson } from "./send";

export interface FindingDeadlines {
  critical: number;
  high: number;
  medium: number;
  low: number;
}

export interface Assignment {
  id: number;
  previous_owner: UserRef | null;
  owner: UserRef | null;
  previous_due_on: string | null;
  due_on: string | null;
  reason: string;
  changed_by: UserRef;
  changed_at: string;
}

/** Leave a field out to keep it; ``owner_user_id: null`` clears the owner. */
export interface AssignmentChange {
  owner_user_id?: number | null;
  due_on?: string;
  reason: string;
}

const DEADLINES = "/api/v1/settings/finding-deadlines";

export function getAssignments(findingId: number, signal: AbortSignal): Promise<Assignment[]> {
  return getJson<{ items: Assignment[] }>(
    `/api/v1/findings/${String(findingId)}/assignments`,
    {},
    signal,
  ).then((page) => page.items);
}

export function getOwnerCandidates(signal: AbortSignal): Promise<UserRef[]> {
  return getJson<{ items: UserRef[] }>("/api/v1/finding-owners", {}, signal).then(
    (page) => page.items,
  );
}

export async function changeAssignment(
  findingId: number,
  change: AssignmentChange,
  csrf: string,
): Promise<FindingDetail> {
  const result = await sendJson<FindingDetail>(
    "PUT",
    `/api/v1/findings/${String(findingId)}/assignment`,
    change,
    csrf,
    {
      resolved: "A resolved finding keeps its owner and deadline.",
      unchanged: "Nothing would change.",
    },
  );
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function getFindingDeadlines(signal: AbortSignal): Promise<FindingDeadlines> {
  return getJson<FindingDeadlines>(DEADLINES, {}, signal);
}

export async function saveFindingDeadlines(
  value: FindingDeadlines,
  csrf: string,
): Promise<FindingDeadlines> {
  const result = await sendJson<FindingDeadlines>("PUT", DEADLINES, value, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}
