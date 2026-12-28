// The instance check-in (ADR-0033): Settings → Check-in.

import { getJson } from "./client";
import { sendJson } from "./send";

export type CheckInLevel = "limited" | "extended";
export type CheckInBody = Record<string, unknown>;

export interface CheckInInfo {
  level: CheckInLevel;
  level_changed_at: string | null;
  level_changed_by: string | null;
  not_sent: "sandbox" | "development_mode" | null;
  registry_url: string;
  next_body: CheckInBody;
  examples: Record<CheckInLevel, CheckInBody>;
  token: string | null;
  registered_at: string | null;
  last_attempt_at: string | null;
  last_outcome: "registered" | "checked_in" | "reactivated" | "failed" | null;
  last_error: string | null;
  last_success_at: string | null;
}

const CHECK_IN = "/api/v1/settings/check-in";

export function getCheckIn(signal?: AbortSignal): Promise<CheckInInfo> {
  return getJson(CHECK_IN, undefined, signal);
}

export async function putCheckInLevel(
  level: CheckInLevel,
  csrfToken: string,
): Promise<CheckInInfo> {
  const saved = await sendJson<CheckInInfo>("PUT", CHECK_IN, { level }, csrfToken);
  if (!saved) throw new Error("No answer");
  return saved;
}
