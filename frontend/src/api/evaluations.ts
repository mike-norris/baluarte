/** Types and calls for stored evaluation results and findings (backend/README.md). */

import { getJson } from "./client";
import type { AsOfAnswer } from "../asof/format";

export type Outcome = "pass" | "fail" | "unknown" | "unsupported" | "excepted";
export type FindingState = "open" | "resolved" | "excepted";
export type Severity = "low" | "medium" | "high" | "critical";

export const outcomes: readonly Outcome[] = ["pass", "fail", "unknown", "unsupported", "excepted"];
export const severities: readonly Severity[] = ["critical", "high", "medium", "low"];

export function isSeverity(value: string): value is Severity {
  return (severities as readonly string[]).includes(value);
}

export interface EvaluationRun {
  id: number;
  status: "running" | "succeeded" | "failed";
  started_at: string;
  finished_at: string | null;
  projects: number;
  /** ``outcomes`` counts every rule result in the run; ``findings`` counts transitions. */
  counts: {
    outcomes?: Partial<Record<Outcome, number>>;
    findings?: Record<string, number>;
  };
  error: string | null;
}

export interface EvaluationFreshness {
  status: "not_configured" | "failed" | "never" | "stale" | "fresh";
  checked_at: string;
  stale_after_minutes: number;
  running: boolean;
  queued: boolean;
  /** A project discovery finished after the latest successful evaluation started. */
  behind_collection: boolean;
  last_run: EvaluationRun | null;
  last_success_at: string | null;
}

export interface ProjectRef {
  gitlab_id: number;
  path: string;
  state: string;
}

export interface PolicyVersionRef {
  policy_id: number;
  name: string;
  version: number;
}

export type UnknownReason =
  | "target_not_in_inventory"
  | "target_missing"
  | "target_inaccessible"
  | "collection_not_configured"
  | "collection_failed"
  | "collection_never"
  | "collection_stale"
  | "target_collection_error"
  | "ancestry_incomplete"
  | "capability_unknown"
  | "value_unknown"
  | "evidence_missing"
  | "evidence_digest_mismatch"
  | "evidence_mismatch"
  | "security_policies_unread"
  | "security_policy_type_unsupported"
  | "security_policy_truncated"
  | "security_policy_yaml_invalid";

/** One stored, immutable rule result. ``observed`` is null when the value is not known. */
export interface Evaluation {
  id: number;
  evaluation_run_id: number | null;
  observation_id: number | null;
  project: ProjectRef;
  policy: PolicyVersionRef;
  rule_id: string;
  rule_type: string;
  severity: string;
  outcome: Outcome;
  reason: string;
  unknown_reasons: UnknownReason[];
  expected: unknown;
  observed: unknown;
  source: string;
  observed_at: string | null;
  capability: { name: string | null; status: string };
  collection: { kind: string; status: string; last_success_at: string | null };
  ancestry: string;
  evaluated_at: string;
  /** The exception that waived this failure; set exactly when ``outcome`` is ``excepted``. */
  exception_id: number | null;
}

/** The exception waiving a finding; an ended one reads ``in_force: false``. */
export interface FindingException {
  id: number;
  expires_at: string;
  in_force: boolean;
}

export interface Finding {
  id: number;
  project: ProjectRef;
  policy: PolicyVersionRef;
  rule_id: string;
  severity: string;
  state: FindingState;
  /** The latest result; only its rule type is read from a list. */
  latest_evaluation?: { rule_type: string };
  resolution: string | null;
  latest_outcome: Outcome;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at: string | null;
  /** While ``state`` is ``excepted``, the exception waiving the failure. */
  exception: FindingException | null;
  /** The controls its rule type counts toward, from the effective mapping. */
  controls?: FindingControl[];
  /** Today's owner and deadline (null with ``as_of``); ``due_on`` is the last day to fix it. */
  owner?: UserRef | null;
  due_on?: string | null;
  due_source?: "default" | "person" | null;
  /** Open with its deadline passed. */
  overdue?: boolean;
}

/** A person by name; the API never sends email addresses here. */
export interface UserRef {
  id: number;
  name: string;
}

/** A framework control a finding's rule type is mapped to. */
export interface FindingControl {
  framework: string;
  id: string;
}

export interface FindingDetail extends Finding, AsOfAnswer {
  latest_evaluation: Evaluation;
  /** Whether the caller may change the owner or deadline. */
  can_assign?: boolean;
}

export interface FindingPage extends AsOfAnswer {
  items: Finding[];
  next_after_id: number | null;
}

export interface EvaluationPage extends AsOfAnswer {
  items: Evaluation[];
  next_before_id: number | null;
}

/** Evidence as stored; ``digest_valid`` is recomputed by the API on every read. */
export interface Observation {
  id: number;
  source: string;
  source_ref: string | null;
  collected_at: string;
  collection_status: string;
  payload: Record<string, unknown> | null;
  payload_digest: string | null;
  digest_valid: boolean;
  error: string | null;
  collection_run_id: number | null;
  collection_job_id: number | null;
}

interface ObservationPage {
  items: Observation[];
  next_before_id: number | null;
}

interface RunPage extends AsOfAnswer {
  items: EvaluationRun[];
  next_before_id: number | null;
}

/** Filters the findings API accepts; the Findings page reads the same query parameters. */
export interface FindingFilters {
  state?: FindingState;
  outcome?: Outcome;
  severity?: Severity;
  project?: number;
  policy?: string;
  rule?: string;
  /** A rule type such as ``gitlab.labels.consistent``. */
  rule_type?: string;
  /** A Baluarte tag as ``key:value``. */
  tag?: string;
  /** Open findings past their deadline (``true``), or the others. */
  overdue?: boolean;
  /** ``me``, ``none`` or a user ID. */
  owner?: string;
}

export function getEvaluationFreshness(signal: AbortSignal): Promise<EvaluationFreshness> {
  return getJson<EvaluationFreshness>("/api/v1/evaluations/freshness", {}, signal);
}

/** The most recent successful run within the latest ``limit`` runs, or null. */
export async function latestSuccessfulRun(
  signal: AbortSignal,
  limit = 100,
  asOf: string | null = null,
): Promise<{
  run: EvaluationRun | null;
  newest: EvaluationRun | null;
  /** Every run read, newest first, for trends. */
  history: EvaluationRun[];
  answer: AsOfAnswer;
}> {
  const page = await getJson<RunPage>("/api/v1/evaluations/runs", { limit, as_of: asOf }, signal);
  return {
    run: page.items.find((run) => run.status === "succeeded") ?? null,
    newest: page.items[0] ?? null,
    history: page.items,
    answer: page,
  };
}

export const FINDINGS_PAGE = 200;
export const FINDINGS_MAX_PAGES = 5;

/**
 * Findings matching ``filters``, following ``next_after_id`` for at most ``maxPages`` pages.
 * ``truncated`` is true when more remain, so totals must be read as "at least".
 */
export async function collectFindings(
  filters: FindingFilters,
  signal: AbortSignal,
  maxPages = FINDINGS_MAX_PAGES,
  asOf: string | null = null,
): Promise<{ items: Finding[]; truncated: boolean; answer: AsOfAnswer }> {
  const items: Finding[] = [];
  let afterId: number | null = null;
  let answer: AsOfAnswer = {};
  for (let page = 0; page < maxPages; page += 1) {
    const result: FindingPage = await getJson<FindingPage>(
      "/api/v1/findings",
      { ...filters, after_id: afterId, limit: FINDINGS_PAGE, as_of: asOf },
      signal,
    );
    if (page === 0) answer = result;
    items.push(...result.items);
    afterId = result.next_after_id;
    if (afterId === null) return { items, truncated: false, answer };
  }
  return { items, truncated: true, answer };
}

/** A link to the Findings page with these filters, in the API's parameter names. */
export function findingsHref(filters: FindingFilters): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `/findings?${text}` : "/findings";
}

export const FINDINGS_LIST_PAGE = 50;

export function listFindings(
  filters: FindingFilters,
  afterId: number | null,
  signal?: AbortSignal,
  asOf: string | null = null,
): Promise<FindingPage> {
  return getJson<FindingPage>(
    "/api/v1/findings",
    { ...filters, after_id: afterId, limit: FINDINGS_LIST_PAGE, as_of: asOf },
    signal,
  );
}

export function getFinding(
  id: number,
  signal: AbortSignal,
  asOf: string | null = null,
): Promise<FindingDetail> {
  return getJson<FindingDetail>(`/api/v1/findings/${String(id)}`, { as_of: asOf }, signal);
}

/** Every evaluation of the finding's rule for its project, newest first. */
export function getFindingHistory(
  id: number,
  beforeId: number | null,
  signal?: AbortSignal,
  asOf: string | null = null,
): Promise<EvaluationPage> {
  return getJson<EvaluationPage>(
    `/api/v1/findings/${String(id)}/evaluations`,
    { before_id: beforeId, limit: FINDINGS_LIST_PAGE, as_of: asOf },
    signal,
  );
}

/**
 * The project's observation with this ID, or null when the project has no such observation.
 * The API has no single-observation endpoint, so this reads the project's evidence history
 * starting at that ID.
 */
export async function getObservation(
  projectGitlabId: number,
  observationId: number,
  signal: AbortSignal,
): Promise<Observation | null> {
  const page = await getJson<ObservationPage>(
    `/api/v1/gitlab/projects/${String(projectGitlabId)}/observations`,
    { before_id: observationId + 1, limit: 1 },
    signal,
  );
  const first = page.items[0];
  return first?.id === observationId ? first : null;
}

export interface ResultCounts {
  pass: number;
  fail: number;
  unknown: number;
  unsupported: number;
  excepted: number;
}

export interface RuleResults {
  rule_id: string;
  rule_type: string;
  severity: string;
  results: ResultCounts;
}

export interface VersionResults {
  policy_id: number;
  version: number;
  yaml_digest: string;
  /** Each project once, by its worst result for this version. */
  projects: ResultCounts;
  rules: RuleResults[];
}

export interface BaselineResults {
  name: string;
  projects: ResultCounts;
  /** Newest first. */
  versions: VersionResults[];
}

/** Counts from the latest successful evaluation run only; read them with ``freshness``. */
export interface EvaluationSummary {
  evaluation_run: EvaluationRun | null;
  freshness: EvaluationFreshness;
  baselines: BaselineResults[];
}

export function getEvaluationSummary(
  policy: string | null,
  signal?: AbortSignal,
): Promise<EvaluationSummary> {
  return getJson<EvaluationSummary>("/api/v1/evaluations/summary", { policy }, signal);
}

export interface ProjectEvaluations extends AsOfAnswer {
  project: ProjectRef;
  /** The latest result of each rule in force; empty when the project has none current. */
  items: Evaluation[];
}

export function getProjectEvaluations(
  gitlabId: number,
  signal?: AbortSignal,
  asOf: string | null = null,
): Promise<ProjectEvaluations> {
  return getJson<ProjectEvaluations>(
    `/api/v1/gitlab/projects/${String(gitlabId)}/evaluations`,
    { as_of: asOf },
    signal,
  );
}
