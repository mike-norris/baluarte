/** The organization's own controls (M27.3): their versions, status and review. */

import { ApiError, getJson } from "./client";
import type { ControlCounts, ControlRule, ControlStatus, FrameworkId } from "./controls";
import type { Person } from "./policies";
import { changeFailure, detailMessage, postJson, readDetail } from "./send";
import { scopeHeaders } from "./workspaceChoice";

export type Frequency = "continuous" | "weekly" | "monthly" | "quarterly" | "semiannual" | "annual";
export type StatusKind = "manual" | "not_applicable";
export type VersionState = "proposed" | "active" | "rejected" | "superseded";

export const frequencies: readonly Frequency[] = [
  "continuous",
  "weekly",
  "monthly",
  "quarterly",
  "semiannual",
  "annual",
];

export const frequencyLabels: Record<Frequency, string> = {
  continuous: "Continuously",
  weekly: "Weekly",
  monthly: "Monthly",
  quarterly: "Quarterly",
  semiannual: "Twice a year",
  annual: "Yearly",
};

export const versionStateLabels: Record<VersionState, string> = {
  proposed: "Waiting for review",
  active: "In force",
  rejected: "Rejected",
  superseded: "Replaced",
};

export interface FrameworkControlRef {
  framework: FrameworkId;
  control_id: string;
  title?: string | null;
}

export interface OwnControlFields {
  name: string;
  description: string | null;
  /** Their title or team. */
  owner: string | null;
  /** The person asked to review the control. */
  accountable_user_id: number | null;
  frequency: Frequency | null;
  rule_types: string[];
  framework_controls: FrameworkControlRef[];
  status_kind: StatusKind | null;
  evidence_ref: string | null;
  review_by: string | null;
  retired: boolean;
  justification: string | null;
}

export interface Accountable {
  user_id: number;
  display_name: string | null;
}

/** The accountable person's name, or that no one is. */
export function accountableName(person: Accountable | null): string {
  if (!person) return "No one yet";
  return person.display_name ?? `user ${String(person.user_id)}`;
}

export interface OwnControlVersion extends OwnControlFields {
  accountable: Accountable | null;
  id: number;
  version: number;
  state: VersionState;
  review_required: boolean;
  self_approved: boolean;
  proposed_by: Person;
  proposed_at: string;
  decided_by: Person | null;
  decided_at: string | null;
  decision_note: string | null;
}

export type Counts = ControlCounts;

/** A baseline rule the control compensates for; ended links stay listed. */
export interface CompensatingLink {
  id: number;
  policy_name: string;
  rule_id: string;
  own_control_id: number;
  justification: string;
  created_by: Person;
  created_at: string;
  ended_by: Person | null;
  ended_at: string | null;
}

export interface OwnControl {
  id: number;
  key: string;
  status: ControlStatus;
  counts: Counts;
  version: OwnControlVersion;
  pending: OwnControlVersion | null;
}

export interface OwnControlDetail extends OwnControl {
  rules: (ControlRule & { policy: { name: string; version: number } })[];
  versions: OwnControlVersion[];
  /** Absent from older responses. */
  compensates?: CompensatingLink[];
}

export interface OwnControlList {
  evaluation_run_id: number | null;
  review_required: boolean;
  controls: OwnControl[];
}

const OWN = "/api/v1/own-controls";

export function ownControlPath(id: number): string {
  return `/own-controls/${String(id)}`;
}

export function listOwnControls(signal?: AbortSignal): Promise<OwnControlList> {
  return getJson(OWN, {}, signal);
}

export function getOwnControl(id: number, signal?: AbortSignal): Promise<OwnControlDetail> {
  return getJson(`${OWN}/${String(id)}`, {}, signal);
}

export function addOwnControl(
  key: string,
  fields: OwnControlFields,
  csrfToken: string,
): Promise<OwnControlVersion> {
  return postJson(OWN, { key, ...fields }, csrfToken);
}

export function reviseOwnControl(
  id: number,
  fields: OwnControlFields,
  csrfToken: string,
): Promise<OwnControlVersion> {
  return postJson(`${OWN}/${String(id)}/versions`, fields, csrfToken);
}

export function decideOwnControl(
  versionId: number,
  decision: "approve" | "reject",
  note: string | null,
  csrfToken: string,
): Promise<OwnControlVersion> {
  return postJson(
    `${OWN}/versions/${String(versionId)}/${decision}`,
    note === null ? {} : { note },
    csrfToken,
  );
}

export const MIN_COMPENSATING_JUSTIFICATION = 20;
export const MAX_COMPENSATING_JUSTIFICATION = 2000;

/** Make the control a baseline rule's compensating control. */
export function compensate(
  controlId: number,
  body: { policy_name: string; rule_id: string; justification: string },
  csrfToken: string,
): Promise<CompensatingLink> {
  return postJson(`${OWN}/${String(controlId)}/compensates`, body, csrfToken);
}

/** End a link; the rule's unsupported results are unknown again. */
export function endCompensation(linkId: number, csrfToken: string): Promise<CompensatingLink> {
  return postJson(`/api/v1/compensating-controls/${String(linkId)}/end`, {}, csrfToken);
}

export const MAX_TABLE_BYTES = 2 * 1024 * 1024;

/** The first sheet of a CSV or .xlsx file, as rows of text; the server stores nothing. */
export async function readControlTable(file: File, csrf: string): Promise<string[][]> {
  if (file.size > MAX_TABLE_BYTES) throw new ApiError(413, "A spreadsheet is at most 2 MiB.");
  let response: Response;
  try {
    response = await fetch(`${OWN}/import/read?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        ...scopeHeaders(),
        Accept: "application/json",
        "Content-Type": "application/octet-stream",
        "X-CSRF-Token": csrf,
      },
      body: file,
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    const detail = await readDetail(response);
    throw new ApiError(response.status, changeFailure(response.status, detailMessage(detail)));
  }
  return ((await response.json()) as { rows: string[][] }).rows;
}

export interface ImportControl extends OwnControlFields {
  key: string;
}

export interface ImportedRow {
  key: string;
  action: "add" | "change" | "unchanged";
  changes_met: boolean;
  state: VersionState | null;
  reasons: { code: string; message: string }[];
}

export interface ImportResult {
  applied: boolean;
  rows: ImportedRow[];
}

/** Add or change controls from rows; all or nothing. With ``dryRun``, only says what would happen. */
export function importOwnControls(
  controls: ImportControl[],
  justification: string | null,
  dryRun: boolean,
  csrfToken: string,
): Promise<ImportResult> {
  return postJson(`${OWN}/import`, { controls, justification, dry_run: dryRun }, csrfToken);
}

/** The fields of a version, to edit it as the next one. */
export function fieldsOf(version: OwnControlVersion): OwnControlFields {
  return {
    name: version.name,
    description: version.description,
    owner: version.owner,
    accountable_user_id: version.accountable?.user_id ?? null,
    frequency: version.frequency,
    rule_types: version.rule_types,
    framework_controls: version.framework_controls.map(({ framework, control_id }) => ({
      framework,
      control_id,
    })),
    status_kind: version.status_kind,
    evidence_ref: version.evidence_ref,
    review_by: version.review_by,
    retired: version.retired,
    justification: null,
  };
}

/** Whether the new fields change what counts as met, which needs a justification and review. */
export function changesMet(fields: OwnControlFields, current: OwnControlFields | null): boolean {
  const terms = (f: OwnControlFields | null) =>
    JSON.stringify(
      f === null
        ? [[], null, null, null, false]
        : [
            [...f.rule_types].sort(),
            f.status_kind,
            f.status_kind ? f.evidence_ref || null : null,
            f.status_kind ? f.review_by : null,
            f.retired,
          ],
    );
  return terms(fields) !== terms(current);
}
