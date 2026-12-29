import { providerLabels } from "../api/connections";
import type { Provider } from "../api/workspace";

/** A page on GitLab or GitHub, with the words for a link to it. */
export interface ProviderLink {
  href: string;
  label: string;
}

/** The provider's web address for a project, from the connection's address and its path. */
export function projectUrl(connectionUrl: string, path: string): string {
  return `${new URL(connectionUrl).origin}/${path}`;
}

function providerName(provider: Provider): string {
  return providerLabels[provider] ?? "GitLab";
}

/** The group or organization holding a project. */
function owner(path: string): string {
  return path.slice(0, Math.max(path.lastIndexOf("/"), 0));
}

type Place = (project: string, origin: string, path: string) => string;

/** Where each rule type is fixed: the settings page that changes what the rule checks. */
const GITLAB: Record<string, Place> = {
  "gitlab.project.merge_request_approvals": (p) => `${p}/-/settings/merge_requests`,
  "gitlab.branch.default_protected": (p) => `${p}/-/settings/repository`,
  "gitlab.project.visibility": (p) => `${p}/edit`,
  "gitlab.project.privileged_members": (p) => `${p}/-/project_members`,
  "gitlab.project.access_tokens": (p) => `${p}/-/settings/access_tokens`,
  "gitlab.group.two_factor_required": (_p, origin, path) =>
    `${origin}/groups/${owner(path)}/-/edit`,
  "gitlab.labels.consistent": (p) => `${p}/-/labels`,
  "gitlab.security_policy.approval": (p) => `${p}/-/security/policies`,
  "gitlab.security_policy.scan_execution": (p) => `${p}/-/security/policies`,
  "gitlab.change.reviewed": (p) => `${p}/-/merge_requests?state=merged`,
  "gitlab.change.pipeline_passed": (p) => `${p}/-/merge_requests?state=merged`,
  "gitlab.change.deployed_after_review": (p) => `${p}/-/environments`,
  "gitlab.change.privileged_active": (p) => `${p}/-/project_members`,
  "gitlab.release.follows_practice": (p) => `${p}/-/releases`,
  "gitlab.deployment.triggerer_cannot_approve": (p) => `${p}/-/settings/ci_cd`,
};

/** GitHub evaluates the same rule types, plus its own; fixes live under each repository. */
const GITHUB: Record<string, Place> = {
  "gitlab.project.merge_request_approvals": (p) => `${p}/settings/rules`,
  "gitlab.branch.default_protected": (p) => `${p}/settings/rules`,
  "gitlab.project.visibility": (p) => `${p}/settings`,
  "gitlab.project.privileged_members": (p) => `${p}/settings/access`,
  "gitlab.group.two_factor_required": (_p, origin, path) =>
    `${origin}/organizations/${owner(path)}/settings/security`,
  "gitlab.labels.consistent": (p) => `${p}/labels`,
  "gitlab.change.reviewed": (p) => `${p}/pulls?q=is%3Apr+is%3Amerged`,
  "gitlab.change.pipeline_passed": (p) => `${p}/pulls?q=is%3Apr+is%3Amerged`,
  "gitlab.change.deployed_after_review": (p) => `${p}/deployments`,
  "gitlab.change.privileged_active": (p) => `${p}/settings/access`,
  "gitlab.release.follows_practice": (p) => `${p}/releases`,
  "gitlab.deployment.triggerer_cannot_approve": (p) => `${p}/settings/environments`,
  "github.repository.security_features": (p) => `${p}/settings/security_analysis`,
};

/** Bitbucket keeps a repository's settings under its ``admin`` pages. */
const BITBUCKET: Record<string, Place> = {
  "gitlab.project.merge_request_approvals": (p) => `${p}/admin/branch-restrictions`,
  "gitlab.branch.default_protected": (p) => `${p}/admin/branch-restrictions`,
  "gitlab.project.visibility": (p) => `${p}/admin`,
  "gitlab.project.privileged_members": (p) => `${p}/admin/permissions`,
  "gitlab.change.reviewed": (p) => `${p}/pull-requests/?state=MERGED`,
  "gitlab.change.pipeline_passed": (p) => `${p}/pipelines`,
  "gitlab.change.deployed_after_review": (p) => `${p}/deployments`,
  "gitlab.change.privileged_active": (p) => `${p}/admin/permissions`,
};

const PLACES: Record<Provider, Record<string, Place>> = {
  gitlab: GITLAB,
  github: GITHUB,
  bitbucket: BITBUCKET,
};

/**
 * The provider page where a failing rule is fixed, or null when there is none to point at.
 * Baluarte's own fixes stay the first choice; this is the way that always exists.
 */
export function fixLink(
  ruleType: string,
  provider: Provider,
  connectionUrl: string,
  path: string,
): ProviderLink | null {
  const place = PLACES[provider][ruleType];
  if (!place) return null;
  const origin = new URL(connectionUrl).origin;
  return {
    href: place(`${origin}/${path}`, origin, path),
    label: `Fix in ${providerName(provider)}`,
  };
}

/** A link to the project itself on its provider. */
export function openLink(provider: Provider, connectionUrl: string, path: string): ProviderLink {
  return {
    href: projectUrl(connectionUrl, path),
    label: `Open in ${providerName(provider)}`,
  };
}
