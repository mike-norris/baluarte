/** Evidence items people add: uploads and references. */

import { ApiError, getJson } from "./client";
import { changeFailure, detailMessage, readDetail, sendJson } from "./send";
import { scopeHeaders } from "./workspaceChoice";

export const ITEMS = "/api/v1/evidence-items";
export const MAX_FILE_BYTES = 25 * 1024 * 1024;

export type EvidenceKind = "file" | "reference";
export type EvidenceState = "draft" | "submitted" | "accepted" | "rejected";
export type Freshness = "fresh" | "stale" | "unknown";

export interface UserRef {
  user_id: number;
  display_name: string | null;
}

export interface ControlLink {
  framework: string;
  version: string;
  control_id: string;
}

/** An own control the item supports, with the control's version when it was linked. */
export interface OwnControlLink {
  key: string;
  version: number;
  name: string;
}

export interface EvidenceItem {
  id: number;
  kind: EvidenceKind;
  title: string;
  description: string;
  owner: UserRef;
  period_start: string | null;
  period_end: string | null;
  valid_until: string | null;
  freshness: Freshness;
  restricted: boolean;
  state: EvidenceState;
  controls: ControlLink[];
  own_controls: OwnControlLink[];
  supersedes_id: number | null;
  superseded_by_id: number | null;
  filename: string | null;
  content_type: string | null;
  size_bytes: number | null;
  sha256: string | null;
  file_removed_at: string | null;
  url: string | null;
  check_status: "reachable" | "unreachable" | null;
  checked_at: string | null;
  check_http_status: number | null;
  check_sha256: string | null;
  added_by: UserRef;
  added_at: string;
  submitted_at: string | null;
  reviewed_by: UserRef | null;
  reviewed_at: string | null;
  review_note: string | null;
  development_review: boolean;
  /** How Baluarte made the item's file: a settings snapshot or a page capture. */
  capture: EvidenceCapture | null;
}

export interface EvidenceCapture {
  method: "snapshot" | "page";
  /** The project's path, or the captured page's title. */
  subject: string;
  /** A page capture's address, as the person who captured it confirmed it. */
  page_url: string | null;
  captured_at: string;
  sources: {
    observation_id: number;
    source: string;
    source_ref: string | null;
    collected_at: string;
    status: string;
    payload_digest: string | null;
  }[];
}

export interface EvidenceItemsPage {
  items: EvidenceItem[];
  checks_enabled: boolean;
}

export interface ControlInput {
  framework: string;
  control_id: string;
}

export interface EvidenceItemInput {
  kind: EvidenceKind;
  title: string;
  description: string;
  valid_until: string | null;
  period_start: string | null;
  period_end: string | null;
  restricted: boolean;
  controls: ControlInput[];
  own_controls: string[];
  url?: string;
  supersedes_id?: number;
}

export function listEvidenceItems(
  filters: { state?: EvidenceState | null; control?: string | null; ownControl?: string | null },
  signal?: AbortSignal,
): Promise<EvidenceItemsPage> {
  return getJson(
    ITEMS,
    {
      state: filters.state ?? null,
      control: filters.control ?? null,
      own_control: filters.ownControl ?? null,
    },
    signal,
  );
}

export function getEvidenceItem(id: number, signal?: AbortSignal): Promise<EvidenceItem> {
  return getJson(`${ITEMS}/${String(id)}`, {}, signal);
}

async function required<T>(result: Promise<T | null>): Promise<T> {
  const value = await result;
  if (value === null) throw new ApiError(204, "The API returned no content.");
  return value;
}

export function addEvidenceItem(input: EvidenceItemInput, csrf: string): Promise<EvidenceItem> {
  return required(sendJson<EvidenceItem>("POST", ITEMS, input, csrf));
}

/** A draft file item holding a PDF of a project's settings as last read. */
export function addSnapshot(
  input: Omit<EvidenceItemInput, "kind" | "url" | "supersedes_id"> & { gitlab_id: number },
  csrf: string,
): Promise<EvidenceItem> {
  return required(sendJson<EvidenceItem>("POST", `${ITEMS}/snapshots`, input, csrf));
}

export function evidenceAction(
  id: number,
  action: "submit" | "accept" | "reject" | "check",
  csrf: string,
  note?: string,
): Promise<EvidenceItem> {
  const body = action === "accept" || action === "reject" ? { note: note ?? null } : undefined;
  return required(sendJson<EvidenceItem>("POST", `${ITEMS}/${String(id)}/${action}`, body, csrf));
}

export async function deleteEvidenceItem(id: number, csrf: string): Promise<void> {
  await sendJson("DELETE", `${ITEMS}/${String(id)}`, undefined, csrf);
}

async function putRaw(path: string, body: Blob, csrf: string): Promise<EvidenceItem> {
  if (body.size > MAX_FILE_BYTES) throw new ApiError(413, "A file is at most 25 MiB.");
  let response: Response;
  try {
    response = await fetch(path, {
      method: "PUT",
      credentials: "same-origin",
      headers: {
        ...scopeHeaders(),
        Accept: "application/json",
        "Content-Type": "application/octet-stream",
        "X-CSRF-Token": csrf,
      },
      body,
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    const detail = await readDetail(response);
    throw new ApiError(response.status, changeFailure(response.status, detailMessage(detail)));
  }
  return (await response.json()) as EvidenceItem;
}

/** Upload a draft file item's file as the raw request body. */
export function uploadEvidenceFile(id: number, file: File, csrf: string): Promise<EvidenceItem> {
  return putRaw(
    `${ITEMS}/${String(id)}/file?filename=${encodeURIComponent(file.name)}`,
    file,
    csrf,
  );
}

/** One PNG frame of a shared tab, with the page's address as the person confirmed it. */
export function uploadPageCapture(
  id: number,
  image: Blob,
  page: { url: string; title: string },
  csrf: string,
): Promise<EvidenceItem> {
  const query = new URLSearchParams({ page_url: page.url, page_title: page.title });
  return putRaw(`${ITEMS}/${String(id)}/capture?${query.toString()}`, image, csrf);
}

export function fileHref(id: number): string {
  return `${ITEMS}/${String(id)}/file`;
}

export const stateLabels: Record<EvidenceState, string> = {
  draft: "Draft",
  submitted: "Waiting for review",
  accepted: "Accepted",
  rejected: "Rejected",
};

export const freshnessLabels: Record<Freshness, string> = {
  fresh: "Fresh",
  stale: "Stale",
  unknown: "No freshness date",
};
