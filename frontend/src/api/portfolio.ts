/**
 * Client for portfolio planning (roadmap M18.1): portfolios, programs, initiatives and
 * milestones at fixed levels, with product labels on initiatives.
 */

import { ApiError, getJson } from "./client";
import type { Person as Actor } from "./policies";
import { sendJson, type Method } from "./send";

export type Level = "portfolio" | "program" | "initiative" | "milestone";
export type PlanState = "proposed" | "active" | "on_hold" | "done" | "cancelled";
export type Priority = "critical" | "high" | "medium" | "low";

export const PARENT: Record<Level, Level | null> = {
  portfolio: null,
  program: "portfolio",
  initiative: "program",
  milestone: "initiative",
};
export const LEVELS: Record<Level, string> = {
  portfolio: "Portfolio",
  program: "Program",
  initiative: "Initiative",
  milestone: "Milestone",
};
export const STATES: Record<PlanState, string> = {
  proposed: "Proposed",
  active: "Active",
  on_hold: "On hold",
  done: "Done",
  cancelled: "Cancelled",
};
export const PRIORITIES: Record<Priority, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

export interface Product {
  id: number;
  name: string;
  archived_at: string | null;
}

export interface PlanItem {
  id: number;
  level: Level;
  parent_id: number | null;
  name: string;
  description: string | null;
  owner: Actor | null;
  state: PlanState;
  priority: Priority;
  start_on: string | null;
  target_on: string | null;
  products: Product[];
  created_by: Actor;
  created_at: string;
  updated_at: string;
}

export interface PlanChange {
  id: number;
  field: string;
  before: unknown;
  after: unknown;
  reason: string | null;
  changed_by: Actor;
  changed_at: string;
}

export interface PlanItemDetail extends PlanItem {
  children: PlanItem[];
  history: PlanChange[];
}

export interface ItemInput {
  level: Level;
  parent_id: number | null;
  name: string;
  priority: Priority;
  start_on: string | null;
  target_on: string | null;
}

export type ItemPatch = Partial<{
  name: string;
  description: string | null;
  state: PlanState;
  priority: Priority;
  start_on: string | null;
  target_on: string | null;
  reason: string | null;
}>;

const BASE = "/api/v1/portfolio";

async function send<T>(method: Method, path: string, body: unknown, csrf: string): Promise<T> {
  const result = await sendJson<T>(method, `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function listItems(signal?: AbortSignal): Promise<PlanItem[]> {
  return getJson(`${BASE}/items`, undefined, signal);
}

export function getItem(id: number, signal?: AbortSignal): Promise<PlanItemDetail> {
  return getJson(`${BASE}/items/${String(id)}`, undefined, signal);
}

export function createItem(body: ItemInput, csrf: string): Promise<PlanItemDetail> {
  return send("POST", "/items", body, csrf);
}

export function changeItem(id: number, body: ItemPatch, csrf: string): Promise<PlanItemDetail> {
  return send("PATCH", `/items/${String(id)}`, body, csrf);
}

export function labelItem(id: number, productIds: number[], csrf: string): Promise<PlanItemDetail> {
  return send("PUT", `/items/${String(id)}/products`, { product_ids: productIds }, csrf);
}

export function listProducts(signal?: AbortSignal): Promise<Product[]> {
  return getJson(`${BASE}/products`, undefined, signal);
}

export function addProduct(name: string, csrf: string): Promise<Product> {
  return send("POST", "/products", { name }, csrf);
}

export interface PlanLink {
  id: number;
  item_id: number;
  scope: "initiative" | "milestone";
  target_kind: "project" | "epic" | "issue" | "merge_request";
  target_key: string;
  connection_id: number;
  reference: string;
  effective_from: string;
  effective_to: string | null;
  reason: string | null;
  created_by: Actor;
  created_at: string;
  ended_by: Actor | null;
  ended_at: string | null;
  end_reason: string | null;
}

export interface Delivery {
  on: string;
  issues_open: number;
  issues_closed: number;
  issues_unknown: number;
  merged: number;
  merge_requests_unknown: number;
  read_at: string | null;
  notes: string[];
}

export const LINK_KINDS: Record<PlanLink["target_kind"], string> = {
  project: "Project",
  epic: "Epic",
  issue: "Issue",
  merge_request: "Merge or pull request",
};

export function listLinks(id: number, signal?: AbortSignal): Promise<PlanLink[]> {
  return getJson(`${BASE}/items/${String(id)}/links`, undefined, signal);
}

export function addLink(
  id: number,
  body: { reference: string; effective_from: string | null; reason: string | null },
  csrf: string,
): Promise<PlanLink> {
  return send("POST", `/items/${String(id)}/links`, body, csrf);
}

export function endLink(
  id: number,
  body: { effective_to: string; reason: string },
  csrf: string,
): Promise<PlanLink> {
  return send("POST", `/links/${String(id)}/end`, body, csrf);
}

export function getDelivery(id: number, signal?: AbortSignal): Promise<Delivery> {
  return getJson(`${BASE}/items/${String(id)}/delivery`, undefined, signal);
}
