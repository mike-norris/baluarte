/**
 * Client for period closing (roadmap M17.4): finance closes calendar months in order, freezing
 * their cost; later changes are posted as adjustments when the next month closes.
 */

import { ApiError, getJson } from "./client";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export interface Close {
  id: number;
  month: string;
  reporting_currency: string | null;
  totals: {
    hours: string;
    actual: string;
    capex: string;
    opex: string;
    provisional: string;
    unpriced_hours: string;
    adjustments?: { amount: string; capex: string; opex: string; provisional: string };
    outstanding?: {
      person: string;
      period_start: string;
      period_end: string;
      state: string | null;
    }[];
  };
  lines: number;
  adjustments: number;
  digest: string;
  note: string | null;
  closed_by: Actor;
  closed_at: string;
  reopened_by: Actor | null;
  reopened_at: string | null;
  reopen_reason: string | null;
}

export interface Adjustment {
  id: number | null;
  close_id: number | null;
  month: string;
  line_key: string;
  kind: "added" | "changed" | "removed";
  person_id: number;
  work_date: string;
  reference: string | null;
  category: string | null;
  previous_line_id: number | null;
  previous_state: string | null;
  state: string | null;
  hours_delta: string;
  amount_delta: string;
  capex_delta: string;
  opex_delta: string;
  provisional_delta: string;
}

export interface Periods {
  closes: Close[];
  next_month: string | null;
  pending_adjustments: Adjustment[];
}

const BASE = "/api/v1/finance/periods";

async function send<T>(path: string, body: unknown, csrf: string): Promise<T> {
  const result = await sendJson<T>("POST", `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function getPeriods(signal?: AbortSignal): Promise<Periods> {
  return getJson(BASE, undefined, signal);
}

export function closeMonth(month: string, note: string, csrf: string): Promise<Close> {
  return send("", { month, note: note.trim() || null }, csrf);
}

export function reopenMonth(month: string, reason: string, csrf: string): Promise<Close> {
  return send(`/${month}/reopen`, { reason }, csrf);
}
