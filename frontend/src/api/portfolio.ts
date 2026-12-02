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

// Dependencies, risks, assumptions and delivery status (M18.3) ----------------------------------

export type DependencyKind = "blocks" | "relates";
export type RiskLevel = "low" | "medium" | "high";
export type RiskState = "open" | "mitigated" | "accepted" | "closed";
export type AssumptionState = "open" | "held" | "broken";
export type Status = "on_track" | "at_risk" | "off_track";

export const STATUSES: Record<Status, string> = {
  on_track: "On track",
  at_risk: "At risk",
  off_track: "Off track",
};
export const RISK_STATES: Record<RiskState, string> = {
  open: "Open",
  mitigated: "Mitigated",
  accepted: "Accepted",
  closed: "Closed",
};

export interface Dependency {
  id: number;
  item_id: number;
  item_name: string;
  depends_on_id: number;
  depends_on_name: string;
  depends_on_target_on: string | null;
  kind: DependencyKind;
  late: boolean;
  reason: string | null;
  created_by: Actor;
  created_at: string;
}

export interface RecordChange {
  field: string;
  before: unknown;
  after: unknown;
  reason: string | null;
  changed_by: Actor;
  changed_at: string;
}

export interface Risk {
  id: number;
  item_id: number;
  title: string;
  owner: Actor | null;
  likelihood: RiskLevel;
  impact: RiskLevel;
  mitigation: string | null;
  state: RiskState;
  state_reason: string | null;
  review_on: string | null;
  review_due: boolean;
  created_by: Actor;
  created_at: string;
  updated_at: string;
  history: RecordChange[];
}

export interface Assumption {
  id: number;
  item_id: number;
  statement: string;
  owner: Actor | null;
  check_by: string | null;
  check_due: boolean;
  state: AssumptionState;
  created_by: Actor;
  created_at: string;
  updated_at: string;
  history: RecordChange[];
}

export interface StatusReport {
  id: number;
  status: Status;
  note: string | null;
  reported_by: Actor;
  reported_at: string;
}

export interface Standing {
  on: string;
  statuses: StatusReport[];
  delivery: Delivery;
  milestones: {
    id: number;
    name: string;
    state: PlanState;
    target_on: string | null;
    late: boolean;
  }[];
  dependencies: Dependency[];
  open_risks: number;
  broken_assumptions: number;
}

const item = (id: number, rest: string) => `/items/${String(id)}/${rest}`;

export function listDependencies(id: number, signal?: AbortSignal): Promise<Dependency[]> {
  return getJson(`${BASE}${item(id, "dependencies")}`, undefined, signal);
}

export function addDependency(
  id: number,
  body: { depends_on_id: number; kind: DependencyKind; reason: string | null },
  csrf: string,
): Promise<Dependency> {
  return send("POST", item(id, "dependencies"), body, csrf);
}

export function endDependency(id: number, reason: string, csrf: string): Promise<Dependency> {
  return send("POST", `/dependencies/${String(id)}/end`, { reason }, csrf);
}

export function listRisks(id: number, signal?: AbortSignal): Promise<Risk[]> {
  return getJson(`${BASE}${item(id, "risks")}`, undefined, signal);
}

export function addRisk(
  id: number,
  body: { title: string; likelihood: RiskLevel; impact: RiskLevel; mitigation: string | null },
  csrf: string,
): Promise<Risk> {
  return send("POST", item(id, "risks"), body, csrf);
}

export function changeRisk(
  id: number,
  body: { state?: RiskState; state_reason?: string | null; reason?: string | null },
  csrf: string,
): Promise<Risk> {
  return send("PATCH", `/risks/${String(id)}`, body, csrf);
}

export function listAssumptions(id: number, signal?: AbortSignal): Promise<Assumption[]> {
  return getJson(`${BASE}${item(id, "assumptions")}`, undefined, signal);
}

export function addAssumption(
  id: number,
  body: { statement: string; check_by: string | null },
  csrf: string,
): Promise<Assumption> {
  return send("POST", item(id, "assumptions"), body, csrf);
}

export function changeAssumption(
  id: number,
  body: { state: AssumptionState; reason: string | null },
  csrf: string,
): Promise<Assumption> {
  return send("PATCH", `/assumptions/${String(id)}`, body, csrf);
}

export function reportStatus(
  id: number,
  body: { status: Status; note: string | null },
  csrf: string,
): Promise<StatusReport> {
  return send("POST", item(id, "status"), body, csrf);
}

export function getStanding(id: number, signal?: AbortSignal): Promise<Standing> {
  return getJson(`${BASE}${item(id, "standing")}`, undefined, signal);
}
