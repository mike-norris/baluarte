/** The organization's own controls (M27.3): their versions, status and review. */

import { getJson } from "./client";
import type { ControlStatus, FrameworkId } from "./controls";
import type { Person } from "./policies";
import { postJson } from "./send";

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
  owner: string | null;
  frequency: Frequency | null;
  rule_types: string[];
  framework_controls: FrameworkControlRef[];
  status_kind: StatusKind | null;
  evidence_ref: string | null;
  review_by: string | null;
  retired: boolean;
  justification: string | null;
}

export interface OwnControlVersion extends OwnControlFields {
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

export interface Counts {
  pass: number;
  fail: number;
  unknown: number;
  excepted: number;
  projects: number;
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
  rules: {
    policy: { name: string; version: number };
    rule_id: string;
    rule_type: string;
    counts: Counts;
  }[];
  versions: OwnControlVersion[];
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

/** The fields of a version, to edit it as the next one. */
export function fieldsOf(version: OwnControlVersion): OwnControlFields {
  return {
    name: version.name,
    description: version.description,
    owner: version.owner,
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
