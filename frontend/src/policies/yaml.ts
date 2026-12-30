/**
 * The baseline form and its YAML.
 *
 * The form covers the rule types the API knows, one rule of each; label consistency, which follows
 * the label taxonomy, is edited as YAML. Visibility and default-branch protection are switches.
 * The others are cards, off in a blank baseline until added: the two GitLab security policy rules
 * (they need GitLab Ultimate), the access-control and merge request approval rules (requiring
 * approvals needs GitLab Premium, access tokens a Maintainer token, and two-factor enforcement
 * may need an administrator token), and the change rules, which judge the changes merged or
 * pushed to each default branch over a window of days. The recommended baseline switches on all
 * but the security policy rules, and those too where the instance reports security policies.
 * A saved version with anything else (two rules of one type, or a type this UI predates) opens
 * as YAML instead, so the form never drops part of a baseline. The API validates every save;
 * these checks only catch mistakes before the round trip.
 */

import { NAME_PATTERN } from "../api/policies";
import { plural } from "../plural";

export const severities = ["low", "medium", "high", "critical"] as const;
export type Severity = (typeof severities)[number];

export const visibilities = ["private", "internal", "public"] as const;
export type Visibility = (typeof visibilities)[number];

export const severityLabels: Record<Severity, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const visibilityLabels: Record<Visibility, string> = {
  private: "Private",
  internal: "Internal",
  public: "Public",
};

export interface VisibilityRule {
  enabled: boolean;
  id: string;
  allowed: Visibility[];
  severity: Severity;
  description: string;
}

export interface BranchRule {
  enabled: boolean;
  id: string;
  severity: Severity;
  description: string;
}

export const scans = [
  "secret_detection",
  "sast",
  "sast_iac",
  "dependency_scanning",
  "container_scanning",
  "dast",
] as const;
export type Scan = (typeof scans)[number];

export const scanLabels: Record<Scan, string> = {
  secret_detection: "Secret detection",
  sast: "SAST",
  sast_iac: "Infrastructure as code scanning",
  dependency_scanning: "Dependency scanning",
  container_scanning: "Container scanning",
  dast: "DAST",
};

/** A GitLab scan execution policy must run these scans on the default branch. */
export interface ScanRule {
  enabled: boolean;
  id: string;
  scans: Scan[];
  /** When false, a policy that lets a pipeline skip CI doesn't count. */
  allowSkipCi: boolean;
  severity: Severity;
  description: string;
}

/** A GitLab merge request approval policy must require this many approvals. */
export interface ApprovalRule {
  enabled: boolean;
  id: string;
  minApprovals: number;
  forbidAuthorApproval: boolean;
  forbidCommitterApproval: boolean;
  severity: Severity;
  description: string;
}

export const MIN_APPROVALS = 1;
export const MAX_APPROVALS = 20;
export const MIN_POST_MERGE_DAYS = 1;
export const MAX_POST_MERGE_DAYS = 90;

/** The project's own merge request approval settings and rules, for the default branch. */
export interface ProjectApprovalsRule {
  enabled: boolean;
  id: string;
  minApprovals: number;
  forbidAuthorApproval: boolean;
  forbidCommitterApproval: boolean;
  resetApprovalsOnPush: boolean;
  forbidOverride: boolean;
  severity: Severity;
  description: string;
}

export const MIN_PROJECT_APPROVALS = 0;
export const MAX_PROJECT_APPROVALS = 20;

/** At most this many members with Maintainer or Owner access, direct or inherited. */
export interface MembersRule {
  enabled: boolean;
  id: string;
  maxPrivileged: number;
  forbidInactiveAccounts: boolean;
  severity: Severity;
  description: string;
}

export const MIN_PRIVILEGED = 1;
export const MAX_PRIVILEGED = 1000;

/** A group above the project requires two-factor authentication. */
export interface TwoFactorRule {
  enabled: boolean;
  id: string;
  /** Null when any grace period is accepted. */
  maxGraceHours: number | null;
  severity: Severity;
  description: string;
}

export const MIN_GRACE_HOURS = 0;
export const MAX_GRACE_HOURS = 720;

/** Project access tokens expire, and optionally are in use. */
export interface TokensRule {
  enabled: boolean;
  id: string;
  maxLifetimeDays: number;
  /** Null when tokens may go unused for any time. */
  maxUnusedDays: number | null;
  severity: Severity;
  description: string;
}

export const MIN_TOKEN_DAYS = 1;
export const MAX_TOKEN_DAYS = 365;

/** Every change in the window was approved by someone other than its author. */
export interface ReviewedRule {
  enabled: boolean;
  id: string;
  windowDays: number;
  minApprovals: number;
  forbidSelfApproval: boolean;
  allowDirectPush: boolean;
  forbidStaleApproval: boolean;
  /** Days after merge for an independent review in Baluarte to count, or null for none. */
  postMergeReviewDays: number | null;
  severity: Severity;
  description: string;
}

/** Every merged change in the window passed its pipeline, and optionally its tests. */
export interface PipelineRule {
  enabled: boolean;
  id: string;
  windowDays: number;
  requireTests: boolean;
  severity: Severity;
  description: string;
}

/** Every production deployment in the window deployed a reviewed change. */
export interface DeployedRule {
  enabled: boolean;
  id: string;
  windowDays: number;
  /** The shipped change's author, or its only approver, may not start the deployment. */
  forbidAuthorDeploy: boolean;
  severity: Severity;
  description: string;
}

/** Every privileged member acted on a recorded change in the window. */
export interface ActiveRule {
  enabled: boolean;
  id: string;
  windowDays: number;
  severity: Severity;
  description: string;
}

/** Every production release in the window followed the project's release practice. */
export interface ReleaseRule {
  enabled: boolean;
  id: string;
  windowDays: number;
  severity: Severity;
  description: string;
}

/** Whoever starts a pipeline, such as a tag's creator, may not approve its deployments. */
export interface TriggererRule {
  enabled: boolean;
  id: string;
  severity: Severity;
  description: string;
}

export const drifts = [
  "missing",
  "misplaced",
  "misnamed",
  "color",
  "description",
  "duplicate",
  "unknown_label",
] as const;
export type Drift = (typeof drifts)[number];

export const driftLabels: Record<Drift, string> = {
  missing: "Missing labels",
  misplaced: "Labels in the wrong place",
  misnamed: "Misnamed labels",
  color: "Wrong colour",
  description: "Wrong description",
  duplicate: "Duplicates",
  unknown_label: "Labels not in the taxonomy",
};

/** Labels follow the label taxonomy in force, apart from the drift kinds ignored. */
export interface LabelsRule {
  enabled: boolean;
  id: string;
  ignore: Drift[];
  severity: Severity;
  description: string;
}

export const features = [
  "secret_scanning",
  "secret_scanning_push_protection",
  "dependabot_security_updates",
  "code_scanning",
] as const;
export type Feature = (typeof features)[number];

export const featureLabels: Record<Feature, string> = {
  secret_scanning: "Secret scanning",
  secret_scanning_push_protection: "Push protection",
  dependabot_security_updates: "Dependabot security updates",
  code_scanning: "Code scanning",
};

/** GitHub repositories have each chosen security feature on. */
export interface GitHubFeaturesRule {
  enabled: boolean;
  id: string;
  features: Feature[];
  severity: Severity;
  description: string;
}

export const MIN_WINDOW_DAYS = 1;
export const MAX_WINDOW_DAYS = 365;
export const DEFAULT_WINDOW_DAYS = 90;

export interface BaselineForm {
  name: string;
  description: string;
  /** "all" is the scope ["*"]: everywhere the baseline is applied. */
  scope: "all" | "groups";
  groups: string[];
  visibility: VisibilityRule;
  branch: BranchRule;
  /** Off unless added: these depend on GitLab security policies, which need GitLab Ultimate. */
  scan: ScanRule;
  approval: ApprovalRule;
  /** Off unless added: access control and the project's own approval settings. */
  projectApprovals: ProjectApprovalsRule;
  members: MembersRule;
  twoFactor: TwoFactorRule;
  tokens: TokensRule;
  /** Off unless added: change evidence rules. */
  reviewed: ReviewedRule;
  pipeline: PipelineRule;
  deployed: DeployedRule;
  active: ActiveRule;
  /** Off unless added, and not recommended: it needs a release practice assigned. */
  release: ReleaseRule;
  /** Off unless added, and not recommended: deployment approvals need GitLab Premium. */
  triggerer: TriggererRule;
  /** Off unless added: needs a label taxonomy. */
  labels: LabelsRule;
  /** Off unless added: judged on GitHub connections only. */
  githubFeatures: GitHubFeaturesRule;
}

export const VISIBILITY_TYPE = "gitlab.project.visibility";
export const BRANCH_TYPE = "gitlab.branch.default_protected";
export const SCAN_TYPE = "gitlab.security_policy.scan_execution";
export const APPROVAL_TYPE = "gitlab.security_policy.approval";
export const PROJECT_APPROVALS_TYPE = "gitlab.project.merge_request_approvals";
export const MEMBERS_TYPE = "gitlab.project.privileged_members";
export const TWO_FACTOR_TYPE = "gitlab.group.two_factor_required";
export const TOKENS_TYPE = "gitlab.project.access_tokens";
export const REVIEWED_TYPE = "gitlab.change.reviewed";
export const PIPELINE_TYPE = "gitlab.change.pipeline_passed";
export const DEPLOYED_TYPE = "gitlab.change.deployed_after_review";
export const ACTIVE_TYPE = "gitlab.change.privileged_active";
export const RELEASE_TYPE = "gitlab.release.follows_practice";
export const TRIGGERER_TYPE = "gitlab.deployment.triggerer_cannot_approve";
export const LABELS_TYPE = "gitlab.labels.consistent";
export const SECURITY_FEATURES_TYPE = "github.repository.security_features";

/** The scan rule as "Add rule" first shows it. */
export function offScanRule(): ScanRule {
  return {
    enabled: false,
    id: "required-scans",
    scans: ["secret_detection", "sast"],
    allowSkipCi: true,
    severity: "high",
    description: "",
  };
}

/** The approval rule as "Add rule" first shows it. */
export function offApprovalRule(): ApprovalRule {
  return {
    enabled: false,
    id: "required-approvals",
    minApprovals: 1,
    forbidAuthorApproval: false,
    forbidCommitterApproval: false,
    severity: "medium",
    description: "",
  };
}

/** The project approval settings rule as "Add rule" first shows it. */
export function offProjectApprovalsRule(): ProjectApprovalsRule {
  return {
    enabled: false,
    id: "merge-request-approvals",
    minApprovals: 1,
    forbidAuthorApproval: true,
    forbidCommitterApproval: false,
    resetApprovalsOnPush: true,
    forbidOverride: true,
    severity: "high",
    description: "",
  };
}

/** The privileged members rule as "Add rule" first shows it. */
export function offMembersRule(): MembersRule {
  return {
    enabled: false,
    id: "privileged-members",
    maxPrivileged: 5,
    forbidInactiveAccounts: true,
    severity: "medium",
    description: "",
  };
}

/** The two-factor rule as "Add rule" first shows it; 48 hours is GitLab's default grace period. */
export function offTwoFactorRule(): TwoFactorRule {
  return {
    enabled: false,
    id: "two-factor-required",
    maxGraceHours: 48,
    severity: "high",
    description: "",
  };
}

/** The access token rule as "Add rule" first shows it. */
export function offTokensRule(): TokensRule {
  return {
    enabled: false,
    id: "access-token-lifetime",
    maxLifetimeDays: 90,
    maxUnusedDays: null,
    severity: "medium",
    description: "",
  };
}

/** The change review rule as "Add rule" first shows it. */
export function offReviewedRule(): ReviewedRule {
  return {
    enabled: false,
    id: "changes-reviewed",
    windowDays: DEFAULT_WINDOW_DAYS,
    minApprovals: 1,
    forbidSelfApproval: true,
    allowDirectPush: false,
    forbidStaleApproval: false,
    postMergeReviewDays: null,
    severity: "high",
    description: "",
  };
}

/** The change pipeline rule as "Add rule" first shows it. */
export function offPipelineRule(): PipelineRule {
  return {
    enabled: false,
    id: "changes-pipeline-passed",
    windowDays: DEFAULT_WINDOW_DAYS,
    requireTests: false,
    severity: "medium",
    description: "",
  };
}

/** The reviewed deployments rule as "Add rule" first shows it. */
export function offDeployedRule(): DeployedRule {
  return {
    enabled: false,
    id: "deployments-reviewed",
    windowDays: DEFAULT_WINDOW_DAYS,
    forbidAuthorDeploy: false,
    severity: "high",
    description: "",
  };
}

/** The privileged activity rule as "Add rule" first shows it. */
export function offActiveRule(): ActiveRule {
  return {
    enabled: false,
    id: "privileged-active",
    windowDays: DEFAULT_WINDOW_DAYS,
    severity: "medium",
    description: "",
  };
}

/** The rule switches of the form, one per rule type the form can show. */
export function offReleaseRule(): ReleaseRule {
  return {
    enabled: false,
    id: "releases-follow-practice",
    windowDays: DEFAULT_WINDOW_DAYS,
    severity: "high",
    description: "",
  };
}

/** The pipeline-triggerer rule as "Add rule" first shows it. */
export function offTriggererRule(): TriggererRule {
  return {
    enabled: false,
    id: "starter-cannot-approve",
    severity: "high",
    description: "",
  };
}

/** The labels rule as "Add rule" first shows it. */
export function offLabelsRule(): LabelsRule {
  return { enabled: false, id: "labels-consistent", ignore: [], severity: "low", description: "" };
}

/** The GitHub security features rule as "Add rule" first shows it. */
export function offGitHubFeaturesRule(): GitHubFeaturesRule {
  return {
    enabled: false,
    id: "github-security-features",
    features: ["secret_scanning", "secret_scanning_push_protection", "dependabot_security_updates"],
    severity: "high",
    description: "",
  };
}

export const ruleKeys = [
  "visibility",
  "branch",
  "scan",
  "approval",
  "projectApprovals",
  "members",
  "twoFactor",
  "tokens",
  "reviewed",
  "pipeline",
  "deployed",
  "active",
  "release",
  "triggerer",
  "labels",
  "githubFeatures",
] as const;
export type RuleKey = (typeof ruleKeys)[number];

export const ruleKeyTypes: Record<RuleKey, string> = {
  visibility: VISIBILITY_TYPE,
  branch: BRANCH_TYPE,
  scan: SCAN_TYPE,
  approval: APPROVAL_TYPE,
  projectApprovals: PROJECT_APPROVALS_TYPE,
  members: MEMBERS_TYPE,
  twoFactor: TWO_FACTOR_TYPE,
  tokens: TOKENS_TYPE,
  reviewed: REVIEWED_TYPE,
  pipeline: PIPELINE_TYPE,
  deployed: DEPLOYED_TYPE,
  active: ACTIVE_TYPE,
  release: RELEASE_TYPE,
  triggerer: TRIGGERER_TYPE,
  labels: LABELS_TYPE,
  githubFeatures: SECURITY_FEATURES_TYPE,
};

/** Whether the recommended baseline also switches on the two GitLab security policy rules. */
export interface RecommendedOptions {
  /** The instance's detected capabilities say security policies can be read. */
  securityPolicies: boolean;
}

const RECOMMENDED_DESCRIPTION =
  "No public projects; default branches protected; merge requests approved; privileged access, two-factor and access tokens limited; unused privileged access found; changes reviewed, tested and deployed after review.";
const RECOMMENDED_SECURITY_DESCRIPTION = " GitLab scan execution and approval policies in place.";

/**
 * The recommended baseline: every rule that works on any GitLab tier, with the values
 * docs/POLICY_ENGINE.md explains, plus the two GitLab security policy rules when the instance
 * reports security policies. Label consistency follows the label taxonomy and is not included.
 */
export function recommendedBaseline(
  options: RecommendedOptions = { securityPolicies: false },
): BaselineForm {
  const on = <T extends { enabled: boolean }>(rule: T): T => ({ ...rule, enabled: true });
  return {
    name: "recommended-baseline",
    description:
      RECOMMENDED_DESCRIPTION + (options.securityPolicies ? RECOMMENDED_SECURITY_DESCRIPTION : ""),
    scope: "all",
    groups: [],
    visibility: {
      enabled: true,
      id: "project-visibility",
      allowed: ["private", "internal"],
      severity: "high",
      description: "Projects must not be public.",
    },
    branch: {
      enabled: true,
      id: "protected-default-branch",
      severity: "medium",
      description: "The default branch must be covered by a protected-branch rule.",
    },
    scan: options.securityPolicies ? on(offScanRule()) : offScanRule(),
    approval: options.securityPolicies ? on(offApprovalRule()) : offApprovalRule(),
    projectApprovals: on(offProjectApprovalsRule()),
    members: on(offMembersRule()),
    twoFactor: on(offTwoFactorRule()),
    tokens: on(offTokensRule()),
    reviewed: on({ ...offReviewedRule(), forbidStaleApproval: true }),
    pipeline: on(offPipelineRule()),
    deployed: on({ ...offDeployedRule(), forbidAuthorDeploy: true }),
    active: on(offActiveRule()),
    release: offReleaseRule(),
    triggerer: offTriggererRule(),
    labels: offLabelsRule(),
    githubFeatures: offGitHubFeaturesRule(),
  };
}

/**
 * ``form`` with every recommended rule it lacks switched on, and which those were. Rules already
 * on keep their settings. A recommended rule whose ID another rule already uses gets a suffix,
 * so the IDs stay unique.
 */
export function withRecommendedRules(
  form: BaselineForm,
  options: RecommendedOptions,
): { form: BaselineForm; added: RuleKey[] } {
  const recommended = recommendedBaseline(options);
  const next: BaselineForm = { ...form };
  const added: RuleKey[] = [];
  const taken = new Set(ruleKeys.filter((key) => form[key].enabled).map((key) => form[key].id));
  for (const key of ruleKeys) {
    if (form[key].enabled || !recommended[key].enabled) continue;
    const base = recommended[key].id;
    let id = base;
    for (let n = 2; taken.has(id); n += 1) id = `${base}-${String(n)}`;
    taken.add(id);
    // Every key holds its own rule shape, so copying the recommended one keeps it.
    Object.assign(next, { [key]: { ...recommended[key], id } });
    added.push(key);
  }
  return { form: next, added };
}

/** A blank baseline: the project rules offered, none switched on. */
export function emptyBaseline(): BaselineForm {
  return {
    name: "",
    description: "",
    scope: "all",
    groups: [],
    visibility: {
      enabled: false,
      id: "project-visibility",
      allowed: ["private", "internal"],
      severity: "high",
      description: "Projects must not be public.",
    },
    branch: {
      enabled: false,
      id: "protected-default-branch",
      severity: "medium",
      description: "The default branch must be covered by a protected-branch rule.",
    },
    scan: offScanRule(),
    approval: offApprovalRule(),
    projectApprovals: offProjectApprovalsRule(),
    members: offMembersRule(),
    twoFactor: offTwoFactorRule(),
    tokens: offTokensRule(),
    reviewed: offReviewedRule(),
    pipeline: offPipelineRule(),
    deployed: offDeployedRule(),
    active: offActiveRule(),
    release: offReleaseRule(),
    triggerer: offTriggererRule(),
    labels: offLabelsRule(),
    githubFeatures: offGitHubFeaturesRule(),
  };
}

/** A double-quoted YAML scalar; JSON string syntax is valid YAML and escapes everything. */
function quoted(text: string): string {
  return JSON.stringify(text);
}

export function toYaml(form: BaselineForm): string {
  const lines = [
    "apiVersion: baluarte.io/v1alpha1",
    "kind: GitLabBaseline",
    "metadata:",
    `  name: ${form.name.trim()}`,
  ];
  if (form.description.trim()) lines.push(`  description: ${quoted(form.description.trim())}`);
  const groups = form.scope === "all" ? ["*"] : cleanGroups(form.groups);
  lines.push("spec:", "  scope:", `    groups: [${groups.map(quoted).join(", ")}]`, "  rules:");
  if (form.visibility.enabled) {
    const rule = form.visibility;
    const allowed = visibilities.filter((value) => rule.allowed.includes(value));
    lines.push(
      `    - id: ${rule.id}`,
      `      type: ${VISIBILITY_TYPE}`,
      `      allowed: [${allowed.join(", ")}]`,
      `      severity: ${rule.severity}`,
    );
    if (rule.description.trim())
      lines.push(`      description: ${quoted(rule.description.trim())}`);
  }
  if (form.branch.enabled) {
    const rule = form.branch;
    lines.push(
      `    - id: ${rule.id}`,
      `      type: ${BRANCH_TYPE}`,
      "      required: true",
      `      severity: ${rule.severity}`,
    );
    if (rule.description.trim())
      lines.push(`      description: ${quoted(rule.description.trim())}`);
  }
  if (form.scan.enabled) {
    const rule = form.scan;
    lines.push(
      `    - id: ${rule.id}`,
      `      type: ${SCAN_TYPE}`,
      `      scans: [${orderedScans(rule.scans).join(", ")}]`,
      `      allow_skip_ci: ${String(rule.allowSkipCi)}`,
      `      severity: ${rule.severity}`,
    );
    if (rule.description.trim())
      lines.push(`      description: ${quoted(rule.description.trim())}`);
  }
  if (form.approval.enabled) {
    const rule = form.approval;
    lines.push(
      `    - id: ${rule.id}`,
      `      type: ${APPROVAL_TYPE}`,
      `      min_approvals: ${String(rule.minApprovals)}`,
      `      forbid_author_approval: ${String(rule.forbidAuthorApproval)}`,
      `      forbid_committer_approval: ${String(rule.forbidCommitterApproval)}`,
      `      severity: ${rule.severity}`,
    );
    if (rule.description.trim())
      lines.push(`      description: ${quoted(rule.description.trim())}`);
  }
  for (const rule of accessRuleDocuments(form)) {
    const { id, type, description, ...fields } = rule;
    lines.push(`    - id: ${String(id)}`, `      type: ${String(type)}`);
    for (const [key, value] of Object.entries(fields)) {
      if (value !== null) lines.push(`      ${key}: ${String(value)}`);
    }
    if (typeof description === "string") lines.push(`      description: ${quoted(description)}`);
  }
  return `${lines.join("\n")}\n`;
}

/** The form in the shape of a saved version's parsed document, for showing it before saving. */
export function toDocument(form: BaselineForm): Record<string, unknown> {
  const rules: Record<string, unknown>[] = [];
  if (form.visibility.enabled) {
    rules.push({
      id: form.visibility.id,
      type: VISIBILITY_TYPE,
      allowed: form.visibility.allowed,
      severity: form.visibility.severity,
      description: form.visibility.description || null,
    });
  }
  if (form.branch.enabled) {
    rules.push({
      id: form.branch.id,
      type: BRANCH_TYPE,
      required: true,
      severity: form.branch.severity,
      description: form.branch.description || null,
    });
  }
  if (form.scan.enabled) {
    rules.push({
      id: form.scan.id,
      type: SCAN_TYPE,
      scans: orderedScans(form.scan.scans),
      allow_skip_ci: form.scan.allowSkipCi,
      severity: form.scan.severity,
      description: form.scan.description || null,
    });
  }
  if (form.approval.enabled) {
    rules.push({
      id: form.approval.id,
      type: APPROVAL_TYPE,
      min_approvals: form.approval.minApprovals,
      forbid_author_approval: form.approval.forbidAuthorApproval,
      forbid_committer_approval: form.approval.forbidCommitterApproval,
      severity: form.approval.severity,
      description: form.approval.description || null,
    });
  }
  for (const rule of accessRuleDocuments(form)) {
    // The API leaves an optional limit out of the parsed document when it is not set.
    rules.push(
      Object.fromEntries(
        Object.entries(rule).filter(([key, value]) => value !== null || key === "description"),
      ),
    );
  }
  return {
    apiVersion: "baluarte.io/v1alpha1",
    kind: "GitLabBaseline",
    metadata: { name: form.name.trim(), description: form.description.trim() || null },
    spec: {
      scope: { groups: form.scope === "all" ? ["*"] : cleanGroups(form.groups) },
      rules,
    },
  };
}

/**
 * The access-control, project approval and change rules that are on, as document fields in the order
 * the YAML writes them: id, type, the rule's own fields, severity, then description (null when
 * empty). An optional limit that is not set is null.
 */
function accessRuleDocuments(form: BaselineForm): Record<string, unknown>[] {
  const rules: Record<string, unknown>[] = [];
  const { projectApprovals, members, twoFactor, tokens } = form;
  if (projectApprovals.enabled) {
    rules.push({
      id: projectApprovals.id,
      type: PROJECT_APPROVALS_TYPE,
      min_approvals: projectApprovals.minApprovals,
      forbid_author_approval: projectApprovals.forbidAuthorApproval,
      forbid_committer_approval: projectApprovals.forbidCommitterApproval,
      reset_approvals_on_push: projectApprovals.resetApprovalsOnPush,
      forbid_override: projectApprovals.forbidOverride,
      severity: projectApprovals.severity,
      description: projectApprovals.description.trim() || null,
    });
  }
  if (members.enabled) {
    rules.push({
      id: members.id,
      type: MEMBERS_TYPE,
      max_privileged: members.maxPrivileged,
      forbid_inactive_accounts: members.forbidInactiveAccounts,
      severity: members.severity,
      description: members.description.trim() || null,
    });
  }
  if (twoFactor.enabled) {
    rules.push({
      id: twoFactor.id,
      type: TWO_FACTOR_TYPE,
      max_grace_hours: twoFactor.maxGraceHours,
      severity: twoFactor.severity,
      description: twoFactor.description.trim() || null,
    });
  }
  if (tokens.enabled) {
    rules.push({
      id: tokens.id,
      type: TOKENS_TYPE,
      max_lifetime_days: tokens.maxLifetimeDays,
      max_unused_days: tokens.maxUnusedDays,
      severity: tokens.severity,
      description: tokens.description.trim() || null,
    });
  }
  const { reviewed, pipeline, deployed } = form;
  if (reviewed.enabled) {
    rules.push({
      id: reviewed.id,
      type: REVIEWED_TYPE,
      window_days: reviewed.windowDays,
      min_approvals: reviewed.minApprovals,
      forbid_self_approval: reviewed.forbidSelfApproval,
      allow_direct_push: reviewed.allowDirectPush,
      forbid_stale_approval: reviewed.forbidStaleApproval,
      post_merge_review_days: reviewed.postMergeReviewDays,
      severity: reviewed.severity,
      description: reviewed.description.trim() || null,
    });
  }
  if (pipeline.enabled) {
    rules.push({
      id: pipeline.id,
      type: PIPELINE_TYPE,
      window_days: pipeline.windowDays,
      require_tests: pipeline.requireTests,
      severity: pipeline.severity,
      description: pipeline.description.trim() || null,
    });
  }
  if (deployed.enabled) {
    rules.push({
      id: deployed.id,
      type: DEPLOYED_TYPE,
      window_days: deployed.windowDays,
      forbid_author_deploy: deployed.forbidAuthorDeploy,
      severity: deployed.severity,
      description: deployed.description.trim() || null,
    });
  }
  const { active } = form;
  if (active.enabled) {
    rules.push({
      id: active.id,
      type: ACTIVE_TYPE,
      window_days: active.windowDays,
      severity: active.severity,
      description: active.description.trim() || null,
    });
  }
  const { release } = form;
  if (release.enabled) {
    rules.push({
      id: release.id,
      type: RELEASE_TYPE,
      window_days: release.windowDays,
      severity: release.severity,
      description: release.description.trim() || null,
    });
  }
  const { triggerer } = form;
  if (triggerer.enabled) {
    rules.push({
      id: triggerer.id,
      type: TRIGGERER_TYPE,
      severity: triggerer.severity,
      description: triggerer.description.trim() || null,
    });
  }
  const { labels, githubFeatures } = form;
  if (labels.enabled) {
    rules.push({
      id: labels.id,
      type: LABELS_TYPE,
      ignore: drifts.filter((drift) => labels.ignore.includes(drift)),
      severity: labels.severity,
      description: labels.description.trim() || null,
    });
  }
  if (githubFeatures.enabled) {
    rules.push({
      id: githubFeatures.id,
      type: SECURITY_FEATURES_TYPE,
      features: features.filter((feature) => githubFeatures.features.includes(feature)),
      severity: githubFeatures.severity,
      description: githubFeatures.description.trim() || null,
    });
  }
  return rules;
}

function orderedScans(chosen: readonly unknown[]): Scan[] {
  return scans.filter((scan) => chosen.includes(scan));
}

function cleanGroups(groups: string[]): string[] {
  const seen = new Set<string>();
  return groups
    .map((group) => group.trim().replace(/^\/+|\/+$/g, ""))
    .filter((group) => {
      if (!group || seen.has(group)) return false;
      seen.add(group);
      return true;
    });
}

/** Problems to fix before saving, in the order the form shows its fields. */
export function formProblems(form: BaselineForm): string[] {
  const problems: string[] = [];
  if (!NAME_PATTERN.test(form.name.trim())) {
    problems.push(
      "Name: use 1 to 63 lowercase letters, digits and hyphens, starting and ending with a letter or digit.",
    );
  }
  if (form.scope === "groups" && cleanGroups(form.groups).length === 0) {
    problems.push("Groups: enter at least one group path, or choose every group.");
  }
  const rules = [
    form.visibility,
    form.branch,
    form.scan,
    form.approval,
    form.projectApprovals,
    form.members,
    form.twoFactor,
    form.tokens,
    form.reviewed,
    form.pipeline,
    form.deployed,
    form.active,
    form.release,
  ];
  if (!rules.some((rule) => rule.enabled)) {
    problems.push("Rules: turn on at least one rule.");
  }
  if (form.visibility.enabled && form.visibility.allowed.length === 0) {
    problems.push("Project visibility: allow at least one visibility.");
  }
  if (form.scan.enabled && form.scan.scans.length === 0) {
    problems.push("Required scans: choose at least one scan.");
  }
  const approvals = form.approval.minApprovals;
  if (
    form.approval.enabled &&
    (!Number.isInteger(approvals) || approvals < MIN_APPROVALS || approvals > MAX_APPROVALS)
  ) {
    problems.push(
      `Required approvals: enter a whole number from ${String(MIN_APPROVALS)} to ${String(MAX_APPROVALS)}.`,
    );
  }
  const range = (
    label: string,
    value: number | null,
    min: number,
    max: number,
    optional = false,
  ) => {
    if (optional && value === null) return;
    if (value === null || !Number.isInteger(value) || value < min || value > max) {
      problems.push(
        `${label}: enter a whole number from ${String(min)} to ${String(max)}${optional ? ", or leave it empty" : ""}.`,
      );
    }
  };
  if (form.projectApprovals.enabled) {
    range(
      "Project approvals",
      form.projectApprovals.minApprovals,
      MIN_PROJECT_APPROVALS,
      MAX_PROJECT_APPROVALS,
    );
  }
  if (form.members.enabled) {
    range("Privileged members", form.members.maxPrivileged, MIN_PRIVILEGED, MAX_PRIVILEGED);
  }
  if (form.twoFactor.enabled) {
    range(
      "Two-factor grace period",
      form.twoFactor.maxGraceHours,
      MIN_GRACE_HOURS,
      MAX_GRACE_HOURS,
      true,
    );
  }
  if (form.tokens.enabled) {
    range("Access token lifetime", form.tokens.maxLifetimeDays, MIN_TOKEN_DAYS, MAX_TOKEN_DAYS);
    range("Unused access tokens", form.tokens.maxUnusedDays, MIN_TOKEN_DAYS, MAX_TOKEN_DAYS, true);
  }
  if (form.reviewed.enabled) {
    range("Reviewed changes window", form.reviewed.windowDays, MIN_WINDOW_DAYS, MAX_WINDOW_DAYS);
    range("Reviewed changes approvals", form.reviewed.minApprovals, MIN_APPROVALS, MAX_APPROVALS);
    range(
      "Post-merge review",
      form.reviewed.postMergeReviewDays,
      MIN_POST_MERGE_DAYS,
      MAX_POST_MERGE_DAYS,
      true,
    );
  }
  if (form.pipeline.enabled) {
    range("Change pipelines window", form.pipeline.windowDays, MIN_WINDOW_DAYS, MAX_WINDOW_DAYS);
  }
  if (form.deployed.enabled) {
    range(
      "Reviewed deployments window",
      form.deployed.windowDays,
      MIN_WINDOW_DAYS,
      MAX_WINDOW_DAYS,
    );
  }
  if (form.active.enabled) {
    range("Privileged activity window", form.active.windowDays, MIN_WINDOW_DAYS, MAX_WINDOW_DAYS);
  }
  if (form.release.enabled) {
    range("Release practice window", form.release.windowDays, MIN_WINDOW_DAYS, MAX_WINDOW_DAYS);
  }
  if (form.githubFeatures.enabled && form.githubFeatures.features.length === 0) {
    problems.push("GitHub security features: choose at least one feature.");
  }
  return problems;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSeverity(value: unknown): value is Severity {
  return severities.some((severity) => severity === value);
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function isScan(value: unknown): value is Scan {
  return scans.some((scan) => scan === value);
}

/** An optional boolean field: its value, ``fallback`` when absent, or null when not a boolean. */
function flag(value: unknown, fallback: boolean): boolean | null {
  if (value === undefined || value === null) return fallback;
  return typeof value === "boolean" ? value : null;
}

function isWhole(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

/** A window in days: its value, the default when absent, or undefined when not a whole number. */
function windowDays(value: unknown): number | undefined {
  if (value === undefined || value === null) return DEFAULT_WINDOW_DAYS;
  return isWhole(value) ? value : undefined;
}

/** An optional whole number: its value, null when absent, or undefined when not a whole number. */
function optionalWhole(value: unknown): number | null | undefined {
  if (value === undefined || value === null) return null;
  return isWhole(value) ? value : undefined;
}

/**
 * The form for a saved version's parsed ``document``, or null when the form cannot show all of
 * it. Editing then happens in YAML.
 */
export function fromDocument(document: unknown): BaselineForm | null {
  if (!isRecord(document) || !isRecord(document.metadata) || !isRecord(document.spec)) return null;
  const { metadata, spec } = document;
  if (!isRecord(spec.scope) || !Array.isArray(spec.scope.groups) || !Array.isArray(spec.rules)) {
    return null;
  }
  const groups = spec.scope.groups.filter((group): group is string => typeof group === "string");
  const form = emptyBaseline();
  form.name = text(metadata.name);
  form.description = text(metadata.description);
  if (groups.includes("*")) {
    if (groups.length !== 1) return null;
    form.scope = "all";
  } else {
    form.scope = "groups";
    form.groups = groups;
  }
  for (const rule of spec.rules) {
    if (!isRecord(rule) || typeof rule.id !== "string") return null;
    const severity = isSeverity(rule.severity) ? rule.severity : "medium";
    if (rule.type === VISIBILITY_TYPE && !form.visibility.enabled && Array.isArray(rule.allowed)) {
      form.visibility = {
        enabled: true,
        id: rule.id,
        allowed: visibilities.filter((value) => (rule.allowed as unknown[]).includes(value)),
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === BRANCH_TYPE && !form.branch.enabled && rule.required === true) {
      form.branch = { enabled: true, id: rule.id, severity, description: text(rule.description) };
    } else if (rule.type === SCAN_TYPE && !form.scan.enabled && Array.isArray(rule.scans)) {
      const allowSkipCi = flag(rule.allow_skip_ci, true);
      if (!rule.scans.every(isScan) || allowSkipCi === null) return null;
      form.scan = {
        enabled: true,
        id: rule.id,
        scans: orderedScans(rule.scans),
        allowSkipCi,
        severity,
        description: text(rule.description),
      };
    } else if (
      rule.type === APPROVAL_TYPE &&
      !form.approval.enabled &&
      typeof rule.min_approvals === "number" &&
      Number.isInteger(rule.min_approvals)
    ) {
      const author = flag(rule.forbid_author_approval, false);
      const committer = flag(rule.forbid_committer_approval, false);
      if (author === null || committer === null) return null;
      form.approval = {
        enabled: true,
        id: rule.id,
        minApprovals: rule.min_approvals,
        forbidAuthorApproval: author,
        forbidCommitterApproval: committer,
        severity,
        description: text(rule.description),
      };
    } else if (
      rule.type === PROJECT_APPROVALS_TYPE &&
      !form.projectApprovals.enabled &&
      isWhole(rule.min_approvals)
    ) {
      const author = flag(rule.forbid_author_approval, false);
      const committer = flag(rule.forbid_committer_approval, false);
      const reset = flag(rule.reset_approvals_on_push, false);
      const override = flag(rule.forbid_override, false);
      if (author === null || committer === null || reset === null || override === null) {
        return null;
      }
      form.projectApprovals = {
        enabled: true,
        id: rule.id,
        minApprovals: rule.min_approvals,
        forbidAuthorApproval: author,
        forbidCommitterApproval: committer,
        resetApprovalsOnPush: reset,
        forbidOverride: override,
        severity,
        description: text(rule.description),
      };
    } else if (
      rule.type === MEMBERS_TYPE &&
      !form.members.enabled &&
      isWhole(rule.max_privileged)
    ) {
      const inactive = flag(rule.forbid_inactive_accounts, false);
      if (inactive === null) return null;
      form.members = {
        enabled: true,
        id: rule.id,
        maxPrivileged: rule.max_privileged,
        forbidInactiveAccounts: inactive,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === TWO_FACTOR_TYPE && !form.twoFactor.enabled) {
      const grace = optionalWhole(rule.max_grace_hours);
      if (grace === undefined) return null;
      form.twoFactor = {
        enabled: true,
        id: rule.id,
        maxGraceHours: grace,
        severity,
        description: text(rule.description),
      };
    } else if (
      rule.type === TOKENS_TYPE &&
      !form.tokens.enabled &&
      isWhole(rule.max_lifetime_days)
    ) {
      const unused = optionalWhole(rule.max_unused_days);
      if (unused === undefined) return null;
      form.tokens = {
        enabled: true,
        id: rule.id,
        maxLifetimeDays: rule.max_lifetime_days,
        maxUnusedDays: unused,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === REVIEWED_TYPE && !form.reviewed.enabled) {
      const window = windowDays(rule.window_days);
      const approvals = rule.min_approvals === undefined ? 1 : rule.min_approvals;
      const self = flag(rule.forbid_self_approval, true);
      const direct = flag(rule.allow_direct_push, false);
      const stale = flag(rule.forbid_stale_approval, false);
      const afterMerge = optionalWhole(rule.post_merge_review_days);
      if (
        window === undefined ||
        !isWhole(approvals) ||
        self === null ||
        direct === null ||
        stale === null ||
        afterMerge === undefined
      ) {
        return null;
      }
      form.reviewed = {
        enabled: true,
        id: rule.id,
        windowDays: window,
        minApprovals: approvals,
        forbidSelfApproval: self,
        allowDirectPush: direct,
        forbidStaleApproval: stale,
        postMergeReviewDays: afterMerge,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === PIPELINE_TYPE && !form.pipeline.enabled) {
      const window = windowDays(rule.window_days);
      const tests = flag(rule.require_tests, false);
      if (window === undefined || tests === null) return null;
      form.pipeline = {
        enabled: true,
        id: rule.id,
        windowDays: window,
        requireTests: tests,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === DEPLOYED_TYPE && !form.deployed.enabled) {
      const window = windowDays(rule.window_days);
      const authorDeploy = flag(rule.forbid_author_deploy, false);
      if (window === undefined || authorDeploy === null) return null;
      form.deployed = {
        enabled: true,
        id: rule.id,
        windowDays: window,
        forbidAuthorDeploy: authorDeploy,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === ACTIVE_TYPE && !form.active.enabled) {
      const window = windowDays(rule.window_days);
      if (window === undefined) return null;
      form.active = {
        enabled: true,
        id: rule.id,
        windowDays: window,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === RELEASE_TYPE && !form.release.enabled) {
      const window = windowDays(rule.window_days);
      if (window === undefined) return null;
      form.release = {
        enabled: true,
        id: rule.id,
        windowDays: window,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === TRIGGERER_TYPE && !form.triggerer.enabled) {
      form.triggerer = {
        enabled: true,
        id: rule.id,
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === LABELS_TYPE && !form.labels.enabled) {
      const ignore = rule.ignore ?? [];
      if (!Array.isArray(ignore) || !ignore.every((d) => drifts.includes(d as Drift))) return null;
      form.labels = {
        enabled: true,
        id: rule.id,
        ignore: drifts.filter((drift) => ignore.includes(drift)),
        severity,
        description: text(rule.description),
      };
    } else if (rule.type === SECURITY_FEATURES_TYPE && !form.githubFeatures.enabled) {
      const chosen = rule.features;
      if (
        !Array.isArray(chosen) ||
        chosen.length === 0 ||
        !chosen.every((f) => features.includes(f as Feature))
      ) {
        return null;
      }
      form.githubFeatures = {
        enabled: true,
        id: rule.id,
        features: features.filter((feature) => chosen.includes(feature)),
        severity,
        description: text(rule.description),
      };
    } else {
      return null;
    }
  }
  return form;
}

export interface ReadableRule {
  id: string;
  sentence: string;
  detail: string | null;
  severity: Severity;
}

function joinWords(words: string[], conjunction = "or"): string {
  if (words.length <= 1) return words.join("");
  return `${words.slice(0, -1).join(", ")} ${conjunction} ${words[words.length - 1] ?? ""}`;
}

/** "secret detection and SAST": acronyms keep their capitals. */
export function scanWords(chosen: Scan[]): string {
  return joinWords(
    chosen.map((scan) => {
      const label = scanLabels[scan];
      return label === label.toUpperCase() ? label : label.toLowerCase();
    }),
    "and",
  );
}

/** Each rule of a saved version as a sentence, for people who don't read YAML. */
export function readableRules(document: unknown): ReadableRule[] {
  if (!isRecord(document) || !isRecord(document.spec) || !Array.isArray(document.spec.rules)) {
    return [];
  }
  return document.spec.rules.filter(isRecord).map((rule) => {
    const id = text(rule.id);
    const severity = isSeverity(rule.severity) ? rule.severity : "medium";
    const description = text(rule.description) || null;
    if (rule.type === VISIBILITY_TYPE && Array.isArray(rule.allowed)) {
      const allowed = visibilities.filter((value) => (rule.allowed as unknown[]).includes(value));
      const sentence =
        allowed.length === 1 && allowed[0] === "private"
          ? "Projects are private"
          : !allowed.includes("public")
            ? "Projects are not public"
            : `Projects are ${joinWords(allowed.map((value) => visibilityLabels[value].toLowerCase()))}`;
      return {
        id,
        sentence,
        detail: `Allowed: ${allowed.map((value) => visibilityLabels[value].toLowerCase()).join(", ")}.`,
        severity,
      };
    }
    if (rule.type === BRANCH_TYPE) {
      return {
        id,
        sentence:
          rule.required === true
            ? "Every default branch is protected"
            : "Default branch protection is not required",
        detail: description,
        severity,
      };
    }
    if (rule.type === SCAN_TYPE && Array.isArray(rule.scans)) {
      const skip =
        rule.allow_skip_ci === false
          ? "Only policies that forbid skipping CI count; one without a skip_ci setting can be skipped."
          : null;
      return {
        id,
        sentence: `Projects run ${scanWords(orderedScans(rule.scans))} on the default branch through a GitLab scan execution policy`,
        detail: [skip, description].filter(Boolean).join(" ") || null,
        severity,
      };
    }
    if (rule.type === APPROVAL_TYPE && typeof rule.min_approvals === "number") {
      const count = rule.min_approvals;
      const forbidden = [
        rule.forbid_author_approval === true ? "the author" : null,
        rule.forbid_committer_approval === true ? "anyone who committed to it" : null,
      ].filter((who): who is string => who !== null);
      const notBy =
        forbidden.length > 0
          ? `The policy must stop ${joinWords(forbidden)} from approving a merge request.`
          : null;
      return {
        id,
        sentence: `Every merge request to a protected branch needs at least ${plural(count, "approval")} from a GitLab approval policy`,
        detail: [notBy, description].filter(Boolean).join(" ") || null,
        severity,
      };
    }
    const detail = (...parts: (string | null)[]) => parts.filter(Boolean).join(" ") || null;
    if (rule.type === PROJECT_APPROVALS_TYPE && isWhole(rule.min_approvals)) {
      const settings = [
        rule.forbid_author_approval === true
          ? "authors can't approve their own merge requests"
          : null,
        rule.forbid_committer_approval === true ? "committers can't approve" : null,
        rule.reset_approvals_on_push === true ? "a new push removes approvals" : null,
        rule.forbid_override === true ? "a merge request can't change its approval rules" : null,
      ].filter((setting): setting is string => setting !== null);
      return {
        id,
        sentence: `Merge requests to the default branch need at least ${plural(rule.min_approvals, "approval")} under the project's approval rules`,
        detail: detail(
          settings.length > 0 ? `Also: ${joinWords(settings, "and")}.` : null,
          description,
        ),
        severity,
      };
    }
    if (rule.type === MEMBERS_TYPE && isWhole(rule.max_privileged)) {
      return {
        id,
        sentence: `At most ${plural(rule.max_privileged, "member has", "members have")} Maintainer or Owner access to a project`,
        detail: detail(
          rule.forbid_inactive_accounts === true
            ? "No blocked or deactivated account keeps access."
            : null,
          description,
        ),
        severity,
      };
    }
    if (rule.type === TWO_FACTOR_TYPE) {
      const grace = isWhole(rule.max_grace_hours)
        ? ` with a grace period of at most ${plural(rule.max_grace_hours, "hour")}`
        : "";
      return {
        id,
        sentence: `A group above every project requires two-factor authentication${grace}`,
        detail: description,
        severity,
      };
    }
    if (rule.type === TOKENS_TYPE && isWhole(rule.max_lifetime_days)) {
      return {
        id,
        sentence: `Project access tokens expire within ${plural(rule.max_lifetime_days, "day")} of being created`,
        detail: detail(
          isWhole(rule.max_unused_days)
            ? `Each active token was used in the last ${plural(rule.max_unused_days, "day")}.`
            : null,
          description,
        ),
        severity,
      };
    }
    const window = isWhole(rule.window_days) ? rule.window_days : DEFAULT_WINDOW_DAYS;
    const over = `over the last ${plural(window, "day")}`;
    if (rule.type === REVIEWED_TYPE) {
      const approvals = isWhole(rule.min_approvals) ? rule.min_approvals : 1;
      return {
        id,
        sentence: `Every change to a default branch ${over} was approved by at least ${plural(approvals, "person", "people")} other than its author`,
        detail: detail(
          rule.forbid_self_approval === false ? null : "The author's own approval doesn't count.",
          rule.allow_direct_push === true
            ? "Direct pushes are allowed."
            : "A direct push to the default branch fails.",
          rule.forbid_stale_approval === true
            ? "An approval given before the change's last push doesn't count."
            : null,
          isWhole(rule.post_merge_review_days)
            ? `A change merged without that review counts as reviewed after merge if someone else reviews it in Baluarte within ${plural(rule.post_merge_review_days, "day")}.`
            : null,
          description,
        ),
        severity,
      };
    }
    if (rule.type === PIPELINE_TYPE) {
      return {
        id,
        sentence: `Every change merged to a default branch ${over} passed its pipeline`,
        detail: detail(
          rule.require_tests === true
            ? "Its pipeline must have a test report with no failures."
            : null,
          description,
        ),
        severity,
      };
    }
    if (rule.type === DEPLOYED_TYPE) {
      return {
        id,
        sentence: `Every production deployment ${over} deployed a reviewed change`,
        detail: detail(
          rule.forbid_author_deploy === true
            ? "The change's author, or its only approver, may not start the deployment."
            : null,
          description,
        ),
        severity,
      };
    }
    if (rule.type === ACTIVE_TYPE) {
      return {
        id,
        sentence: `Everyone with privileged access acted on a change ${over}`,
        detail: description,
        severity,
      };
    }
    if (rule.type === RELEASE_TYPE) {
      return {
        id,
        sentence: `Every production release ${over} followed the project's release practice`,
        detail: description,
        severity,
      };
    }
    if (rule.type === TRIGGERER_TYPE) {
      return {
        id,
        sentence: "Whoever starts a pipeline cannot approve its deployments",
        detail: description,
        severity,
      };
    }
    if (rule.type === LABELS_TYPE) {
      const ignored = Array.isArray(rule.ignore)
        ? drifts.filter((drift) => (rule.ignore as unknown[]).includes(drift))
        : [];
      const notCounted =
        ignored.length > 0
          ? `Not counted: ${joinWords(
              ignored.map((drift) => driftLabels[drift].toLowerCase()),
              "and",
            )}.`
          : null;
      return {
        id,
        sentence: "Labels on every project and the groups above it follow the label taxonomy",
        detail: detail(notCounted, description),
        severity,
      };
    }
    if (rule.type === SECURITY_FEATURES_TYPE && Array.isArray(rule.features)) {
      const chosen = features.filter((feature) => (rule.features as unknown[]).includes(feature));
      return {
        id,
        sentence: `Every GitHub repository has ${joinWords(
          chosen.map((feature) =>
            feature === "dependabot_security_updates"
              ? featureLabels[feature]
              : featureLabels[feature].toLowerCase(),
          ),
          "and",
        )} on`,
        detail: description,
        severity,
      };
    }
    return { id, sentence: `Rule ${id}`, detail: text(rule.type) || null, severity };
  });
}

/** The groups a saved version is limited to, or null for every group. */
export function scopeGroups(document: unknown): string[] | null {
  if (!isRecord(document) || !isRecord(document.spec) || !isRecord(document.spec.scope)) {
    return null;
  }
  const groups = document.spec.scope.groups;
  if (!Array.isArray(groups)) return null;
  const paths = groups.filter((group): group is string => typeof group === "string");
  return paths.includes("*") ? null : paths;
}
