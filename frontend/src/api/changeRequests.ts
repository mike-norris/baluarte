/** Changes to request: open findings grouped by the one change that clears them (ADR-0030). */

import { ApiError, getJson } from "./client";
import { postJson, readDetail, changeFailure, detailMessage } from "./send";
import { scopeHeaders } from "./workspaceChoice";

export type RequestKind = "setting" | "past_activity" | "not_a_problem";
export type Who =
  | "instance_admin"
  | "group_owner"
  | "organization_owner"
  | "policy_project_maintainer"
  | "project_maintainer"
  | "repository_admin"
  | "nobody";

export interface RequestPlace {
  label: string;
  url: string | null;
  finding_ids: number[];
  detail: string | null;
  clears_on: string | null;
}

export type SavedState = "open" | "sent" | "done" | "withdrawn";
export type Channel = "text" | "export" | "gitlab_issue" | "github_issue";

export interface SavedRef {
  id: number;
  state: SavedState;
  sent_via: Channel | null;
  sent_at: string | null;
  issue_url: string | null;
  new_findings: number;
  suggested_project: string | null;
}

export interface ChangeRequest {
  key: string;
  change: string;
  who: Who;
  who_scope: string;
  who_text: string;
  kind: RequestKind;
  severity: string;
  baluarte_fix: boolean;
  finding_count: number;
  clears_on: string | null;
  places: RequestPlace[];
  saved: SavedRef | null;
}

export interface ChangeRequestPage {
  items: ChangeRequest[];
  cannot_tell: number;
}

export function getChangeRequests(signal?: AbortSignal): Promise<ChangeRequestPage> {
  return getJson("/api/v1/change-requests", {}, signal);
}

export const kindLabels: Record<RequestKind, string> = {
  setting: "Clears when changed",
  past_activity: "Clears as past changes age out",
  not_a_problem: "Not a problem",
};

export interface SavedRequest {
  id: number;
  key: string;
  change: string;
  who: Who;
  who_scope: string;
  who_text: string;
  kind: "setting" | "past_activity";
  severity: string;
  clears_on: string | null;
  state: SavedState;
  created_at: string;
  created_by: string | null;
  sent_via: Channel | null;
  sent_at: string | null;
  sent_by: string | null;
  issue_url: string | null;
  done_at: string | null;
  withdrawn_at: string | null;
  withdrawn_by: string | null;
  withdraw_note: string | null;
  places: RequestPlace[];
  open_findings: number;
  resolved_findings: number;
  suggested_project: string | null;
}

export type SavedFilter = "active" | "done" | "withdrawn";

export const channelLabels: Record<Channel, string> = {
  text: "as text",
  export: "in an export",
  gitlab_issue: "as a GitLab issue",
  github_issue: "as a GitHub issue",
};

const SAVED = "/api/v1/change-requests/saved";

export function getSaved(
  state: SavedFilter,
  signal?: AbortSignal,
): Promise<{ items: SavedRequest[] }> {
  return getJson(SAVED, { state }, signal);
}

export function saveRequest(key: string, csrfToken: string): Promise<SavedRequest> {
  return postJson(SAVED, { key }, csrfToken);
}

export function getMessage(
  id: number,
  signal?: AbortSignal,
): Promise<{ subject: string; body: string }> {
  return getJson(`${SAVED}/${String(id)}/message`, {}, signal);
}

export interface IssueWrites {
  available: boolean;
  reason: string | null;
  provider: "gitlab" | "github" | null;
}

/** "GitLab" or "GitHub": where requests open issues on the connection in use. */
export function issueProvider(writes: IssueWrites | null): string {
  return writes?.provider === "github" ? "GitHub" : "GitLab";
}

export function getIssueWrites(signal?: AbortSignal): Promise<IssueWrites> {
  return getJson("/api/v1/change-requests/issues", {}, signal);
}

export function openIssue(id: number, project: string, csrfToken: string): Promise<SavedRequest> {
  return postJson(`${SAVED}/${String(id)}/issue`, { project }, csrfToken);
}

export function markSentAsText(id: number, csrfToken: string): Promise<SavedRequest> {
  return postJson(`${SAVED}/${String(id)}/sent`, { via: "text" }, csrfToken);
}

export function withdrawRequest(
  id: number,
  note: string,
  csrfToken: string,
): Promise<SavedRequest> {
  return postJson(`${SAVED}/${String(id)}/withdraw`, { note }, csrfToken);
}

export interface ExceptionsResult {
  requested: number[];
  skipped: { project: string; rule_id: string; reason: string }[];
}

export function requestExceptions(
  id: number,
  justification: string,
  csrfToken: string,
): Promise<ExceptionsResult> {
  return postJson(`${SAVED}/${String(id)}/exceptions`, { justification }, csrfToken);
}

/** The saved requests as CSV; open ones among them are recorded as sent by export. */
export async function exportRequests(ids: number[], csrfToken: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`${SAVED}/export`, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        ...scopeHeaders(),
        Accept: "text/csv",
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ ids }),
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    throw new ApiError(
      response.status,
      changeFailure(response.status, detailMessage(await readDetail(response))),
    );
  }
  return response.blob();
}

/** Sandbox only: collect from the fictional providers, read as if each sent change was made. */
export function sandboxCollect(csrfToken: string): Promise<{ job_ids: number[] }> {
  return postJson("/api/v1/change-requests/sandbox-collect", {}, csrfToken);
}
