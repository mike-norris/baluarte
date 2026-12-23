/**
 * Client for CapEx/OpEx classification: capitalization policies, proposals and finance decisions,
 * project phases, which classification applies, and the review queue.
 */

import { ApiError, getJson } from "./client";
import type { Source as LabelSource } from "./labelMaps";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type Treatment = "capex" | "opex" | "mixed";
export type Phase = "preliminary" | "development" | "post_implementation";
export type ClassificationState = "proposed" | "approved" | "rejected" | "withdrawn" | "superseded";
export type TargetKind = "project" | "epic" | "issue" | "category";

export interface PolicyVersion {
  id: number;
  version: number;
  effective_from: string;
  body: string;
  created_by: Actor;
  created_at: string;
}

export interface Policy {
  id: number;
  name: string;
  archived_at: string | null;
  created_by: Actor;
  created_at: string;
  /** Newest first. */
  versions: PolicyVersion[];
}

export interface ProjectPhase {
  id: number;
  project_id: number;
  project: string;
  phase: Phase;
  effective_from: string;
  reason: string | null;
  set_by: Actor;
  set_at: string;
}

export interface Classification {
  id: number;
  target_kind: TargetKind;
  target: string;
  effective_from: string;
  treatment: Treatment;
  capex_percent: number;
  always_opex: boolean;
  rationale: string;
  proposed_treatment: Treatment;
  proposed_capex_percent: number;
  state: ClassificationState;
  proposed_by: Actor;
  proposed_at: string;
  decided_by: Actor | null;
  decided_at: string | null;
  decision_note: string | null;
  policy_version_id: number | null;
  development_review: boolean;
  superseded_at: string | null;
}

export interface Pending {
  target_key: string;
  target_kind: TargetKind | null;
  label: string;
  minutes: number;
  lines: number;
  proposed_id: number | null;
}

export interface Queue {
  since: string;
  until: string;
  proposals: Classification[];
  stale: Classification[];
  pending: Pending[];
}

/** What decided a treatment, most specific first (ADR-0032). */
export type ClassifiedBy =
  "always_opex" | "phase" | "issue" | "label" | "epic" | "epic_label" | "project" | "category";

export const CLASSIFIED_BY: Record<ClassifiedBy, string> = {
  always_opex: "a category that is always OpEx",
  phase: "the project's phase",
  issue: "the issue",
  label: "its label",
  epic: "the epic",
  epic_label: "its epic's label",
  project: "the project",
  category: "the work category",
};

export interface Applied {
  on: string;
  state: "approved" | "pending";
  treatment: Treatment | null;
  capex_percent: number;
  source: ClassifiedBy | null;
  classification_id: number | null;
  policy_version_id: number | null;
  phase: Phase | null;
  proposed_id: number | null;
  label_map_version_id: number | null;
  // How the label map in force saw the item's labels.
  label_source: LabelSource | null;
  labels: string[];
}

export interface Proposal {
  reference: string | null;
  category: string | null;
  treatment: Treatment;
  capex_percent: number | null;
  effective_from: string;
  rationale: string;
  always_opex: boolean;
}

export const PHASES: Record<Phase, string> = {
  preliminary: "Preliminary",
  development: "Development",
  post_implementation: "Post-implementation",
};

/** A treatment in words, such as "Mixed, 60% CapEx". */
export function treatmentLabel(treatment: Treatment, capexPercent: number): string {
  if (treatment === "capex") return "CapEx";
  if (treatment === "opex") return "OpEx";
  return `Mixed, ${String(capexPercent)}% CapEx`;
}

const BASE = "/api/v1/finance";

async function send<T>(path: string, body: unknown, csrf: string): Promise<T> {
  const result = await sendJson<T>("POST", `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function getQueue(signal?: AbortSignal): Promise<Queue> {
  return getJson(`${BASE}/classifications/queue`, undefined, signal);
}

export function listClassifications(
  states: ClassificationState[],
  signal?: AbortSignal,
): Promise<Classification[]> {
  const query = states.map((state) => `state=${state}`).join("&");
  return getJson(`${BASE}/classifications${query ? `?${query}` : ""}`, undefined, signal);
}

export function propose(body: Proposal, csrf: string): Promise<Classification> {
  return send("/classifications", body, csrf);
}

export function approve(
  id: number,
  body: {
    policy_version_id: number;
    treatment?: Treatment;
    capex_percent?: number | null;
    note?: string | null;
  },
  csrf: string,
): Promise<Classification> {
  return send(`/classifications/${String(id)}/approve`, body, csrf);
}

export function reject(id: number, note: string, csrf: string): Promise<Classification> {
  return send(`/classifications/${String(id)}/reject`, { note }, csrf);
}

export function withdraw(id: number, csrf: string): Promise<Classification> {
  return send(`/classifications/${String(id)}/withdraw`, {}, csrf);
}

export function whatApplies(
  reference: string,
  category: string,
  on: string,
  signal?: AbortSignal,
): Promise<Applied> {
  const params: Record<string, string> = {};
  if (reference.trim()) params.reference = reference.trim();
  if (category.trim()) params.category = category.trim();
  if (on) params.on = on;
  return getJson(`${BASE}/classifications/applies`, params, signal);
}

export function listPolicies(signal?: AbortSignal): Promise<Policy[]> {
  return getJson(`${BASE}/policies`, undefined, signal);
}

export function createPolicy(
  body: { name: string; body: string; effective_from: string },
  csrf: string,
): Promise<Policy> {
  return send("/policies", body, csrf);
}

export function addPolicyVersion(
  id: number,
  body: { body: string; effective_from: string },
  csrf: string,
): Promise<Policy> {
  return send(`/policies/${String(id)}/versions`, body, csrf);
}

export function listPhases(signal?: AbortSignal): Promise<ProjectPhase[]> {
  return getJson(`${BASE}/phases`, undefined, signal);
}

export function setPhase(
  body: { project: string; phase: Phase; effective_from: string; reason: string | null },
  csrf: string,
): Promise<ProjectPhase> {
  return send("/phases", body, csrf);
}
