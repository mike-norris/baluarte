/**
 * Client for the label map: which of the organization's labels mean CapEx, OpEx or a mixed
 * share, its versions and decisions, and the coverage of approved time a map gives.
 */

import { ApiError, getJson } from "./client";
import type { Treatment } from "./classifications";
import type { Person as Actor } from "./policies";
import { sendJson } from "./send";

export type LabelMapState = "proposed" | "approved" | "rejected" | "withdrawn" | "superseded";

/** How labels classify a work item's time. */
export type Source =
  | "label"
  | "epic_label"
  | "conflict"
  | "epic_conflict"
  | "epic_unclassified"
  | "epic_unknown"
  | "no_epic"
  | "not_read";

export interface LabelEntry {
  label: string;
  treatment: Treatment;
  capex_percent: number | null;
}

export interface LabelMapVersion {
  id: number;
  version: number;
  effective_from: string;
  policy_version_id: number;
  rationale: string;
  state: LabelMapState;
  proposed_by: Actor;
  proposed_at: string;
  decided_by: Actor | null;
  decided_at: string | null;
  decision_note: string | null;
  development_review: boolean;
  superseded_at: string | null;
  entries: (LabelEntry & { capex_percent: number })[];
}

export interface Flagged {
  reference: string;
  title: string | null;
  source: Source;
  labels: string[];
  minutes: number;
  lines: number;
}

export interface Coverage {
  since: string;
  until: string;
  version_id: number | null;
  item_minutes: number;
  other_minutes: number;
  minutes: Record<Source, number>;
  items: Flagged[];
  epics: Flagged[];
  unused: string[];
}

/** Each source in plain words, in the order shown. */
export const SOURCES: Record<Source, string> = {
  label: "Its own label",
  epic_label: "Its epic's label",
  conflict: "Its labels disagree",
  epic_conflict: "Its epic's labels disagree",
  epic_unclassified: "Epic has no mapped label",
  epic_unknown: "Epic not read yet",
  no_epic: "No label and no epic",
  not_read: "Labels not read yet",
};

export const CLASSIFIED: Source[] = ["label", "epic_label"];

const BASE = "/api/v1/finance/label-maps";

async function send<T>(path: string, body: unknown, csrf: string): Promise<T> {
  const result = await sendJson<T>("POST", `${BASE}${path}`, body, csrf);
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function listLabelMaps(signal?: AbortSignal): Promise<LabelMapVersion[]> {
  return getJson(BASE, undefined, signal);
}

export function proposeLabelMap(
  body: {
    entries: LabelEntry[];
    effective_from: string;
    policy_version_id: number;
    rationale: string;
  },
  csrf: string,
): Promise<LabelMapVersion> {
  return send("", body, csrf);
}

export function approveLabelMap(
  id: number,
  note: string | null,
  csrf: string,
): Promise<LabelMapVersion> {
  return send(`/${String(id)}/approve`, { note }, csrf);
}

export function rejectLabelMap(id: number, note: string, csrf: string): Promise<LabelMapVersion> {
  return send(`/${String(id)}/reject`, { note }, csrf);
}

export function withdrawLabelMap(id: number, csrf: string): Promise<LabelMapVersion> {
  return send(`/${String(id)}/withdraw`, {}, csrf);
}

export function previewLabelMap(entries: LabelEntry[], csrf: string): Promise<Coverage> {
  return send("/preview", { entries }, csrf);
}

/** Coverage of a version, or of the one in force when ``versionId`` is null. */
export function labelMapCoverage(
  versionId: number | null,
  signal?: AbortSignal,
): Promise<Coverage> {
  const params: Record<string, string> = {};
  if (versionId !== null) params.version_id = String(versionId);
  return getJson(`${BASE}/coverage`, params, signal);
}
