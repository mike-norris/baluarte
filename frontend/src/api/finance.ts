/**
 * Client for rates (roadmap M17.1): the reporting currency, exchange rates and each person's
 * rate. Finance only; amounts arrive as decimal strings and are shown as given.
 */

import { ApiError, getJson } from "./client";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type RateKind = "employee" | "contractor";

export interface CurrencyRow {
  id: number;
  currency: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface ReportingCurrency {
  /** Null until finance sets one. */
  currency: string | null;
  history: CurrencyRow[];
}

interface Ended {
  created_by: Actor;
  created_at: string;
  ended_by: Actor | null;
  ended_at: string | null;
  end_reason: string | null;
}

export interface ExchangeRate extends Ended {
  id: number;
  currency: string;
  reporting_currency: string;
  /** One unit of `currency` in `reporting_currency`. */
  rate: string;
  effective_from: string;
  source: string;
}

export interface Rate extends Ended {
  id: number;
  person_id: number;
  person: string;
  kind: RateKind;
  hourly_amount: string;
  currency: string;
  loaded_factor: string;
  loaded_hourly: string;
  effective_from: string;
  note: string | null;
}

export interface PersonRate {
  person_id: number;
  display_name: string;
  active: boolean;
  rate: Rate | null;
  conversion_missing: boolean;
}

export interface PeopleRates {
  on: string;
  reporting_currency: string | null;
  people: PersonRate[];
  missing_rates: number;
  missing_conversions: number;
}

export interface RateInput {
  person_id: number;
  kind: RateKind;
  hourly_amount: string;
  currency: string;
  loaded_factor: string;
  effective_from: string;
  note: string | null;
}

const BASE = "/api/v1/finance";

async function send<T>(path: string, body: unknown, csrf: string): Promise<T> {
  const result = await sendJson<T>("POST", `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

/** A decimal string without trailing zeros, such as "1.3" for "1.3000". */
export function plain(value: string): string {
  return value.includes(".") ? value.replace(/0+$/, "").replace(/\.$/, "") : value;
}

/** An amount with its currency, such as "50 USD". */
export function money(value: string, currency: string): string {
  return `${plain(value)} ${currency}`;
}

export function getCurrency(signal?: AbortSignal): Promise<ReportingCurrency> {
  return getJson(`${BASE}/currency`, undefined, signal);
}

export function setCurrency(
  currency: string,
  reason: string,
  csrf: string,
): Promise<ReportingCurrency> {
  return send("/currency", { currency, reason: reason.trim() || null }, csrf);
}

export function listExchangeRates(
  includeEnded: boolean,
  signal?: AbortSignal,
): Promise<ExchangeRate[]> {
  return getJson(`${BASE}/exchange-rates`, { include_ended: String(includeEnded) }, signal);
}

export function addExchangeRate(
  body: { currency: string; rate: string; effective_from: string; source: string },
  csrf: string,
): Promise<ExchangeRate> {
  return send("/exchange-rates", body, csrf);
}

export function endExchangeRate(id: number, reason: string, csrf: string): Promise<ExchangeRate> {
  return send(`/exchange-rates/${String(id)}/end`, { reason }, csrf);
}

export function listRates(includeEnded: boolean, signal?: AbortSignal): Promise<Rate[]> {
  return getJson(`${BASE}/rates`, { include_ended: String(includeEnded) }, signal);
}

export function addRate(body: RateInput, csrf: string): Promise<Rate> {
  return send("/rates", body, csrf);
}

export function endRate(id: number, reason: string, csrf: string): Promise<Rate> {
  return send(`/rates/${String(id)}/end`, { reason }, csrf);
}

export function getPeopleRates(on: string | null, signal?: AbortSignal): Promise<PeopleRates> {
  return getJson(`${BASE}/people`, on ? { on } : undefined, signal);
}
