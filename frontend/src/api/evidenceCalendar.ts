import { ApiError, getJson } from "./client";
import { detailMessage, readDetail } from "./send";
import { scopeHeaders } from "./workspaceChoice";

export type CalendarKind = "review" | "evidence" | "met_outside" | "out_of_scope" | "exception";

export interface CalendarEntry {
  kind: CalendarKind;
  /** The date it is due, ends or is to be reviewed by. */
  on: string;
  title: string;
  detail: string;
  /** Where to act on it, inside Baluarte. */
  path: string;
  overdue: boolean;
}

export interface EvidenceCalendar {
  today: string;
  until: string;
  entries: CalendarEntry[];
}

export const calendarKindLabels: Record<CalendarKind, string> = {
  review: "Control review",
  evidence: "Evidence freshness",
  met_outside: "Met outside Baluarte",
  out_of_scope: "Out of scope",
  exception: "Exception ends",
};

export const CALENDAR = "/api/v1/evidence-calendar";

export function getEvidenceCalendar(days: number, signal: AbortSignal): Promise<EvidenceCalendar> {
  return getJson(CALENDAR, { days }, signal);
}

export async function exportEvidenceCalendar(days: number): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`${CALENDAR}.csv?days=${String(days)}`, {
      credentials: "same-origin",
      headers: { ...scopeHeaders(), Accept: "text/csv" },
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      detailMessage(await readDetail(response)) ?? "The export failed.",
    );
  }
  return response.blob();
}
