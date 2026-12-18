/** Changes to request: open findings grouped by the one change that clears them (ADR-0030). */

import { getJson } from "./client";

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

export interface ChangeRequest {
  key: string;
  change: string;
  who: Who;
  who_scope: string;
  kind: RequestKind;
  severity: string;
  baluarte_fix: boolean;
  finding_count: number;
  clears_on: string | null;
  places: RequestPlace[];
}

export interface ChangeRequestPage {
  items: ChangeRequest[];
  cannot_tell: number;
}

export function getChangeRequests(signal?: AbortSignal): Promise<ChangeRequestPage> {
  return getJson("/api/v1/change-requests", {}, signal);
}

/** Who makes a change, in words; `scope` names the group, organization or project. */
export function whoText(who: Who, scope: string): string {
  switch (who) {
    case "instance_admin":
      return "A GitLab instance administrator";
    case "group_owner":
      return scope ? `An owner of group ${scope}` : "A group owner";
    case "organization_owner":
      return scope ? `An owner of organization ${scope}` : "An organization owner";
    case "policy_project_maintainer":
      return scope
        ? `A maintainer of group ${scope}'s security policy project`
        : "A maintainer of the group's security policy project";
    case "project_maintainer":
      return scope ? `A maintainer of ${scope}` : "A maintainer of each project";
    case "repository_admin":
      return scope ? `An admin of ${scope}` : "An admin of each repository";
    case "nobody":
      return "Nobody";
  }
}

export const kindLabels: Record<RequestKind, string> = {
  setting: "Clears when changed",
  past_activity: "Clears as past changes age out",
  not_a_problem: "Not a problem",
};
