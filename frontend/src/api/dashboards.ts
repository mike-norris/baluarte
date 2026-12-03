import { getJson } from "./client";

/** The engineering and security dashboards (M19.4), over whole weeks. */
export type DashboardName = "delivery" | "security";
export type DashboardGrouping = "" | "project" | "team" | "initiative";

export interface DashboardMetric {
  key: string;
  label: string;
  unit: "count" | "per_week" | "hours" | "percent";
  formula: string;
  /** Null when unavailable, or when there was nothing to measure. */
  value: number | null;
  detail: Record<string, number>;
  available: boolean;
  /** Why the metric is unavailable: its source data does not exist. */
  reason: string | null;
}

export interface DashboardGroup {
  key: string;
  label: string;
  metrics: DashboardMetric[];
  /** One row per week that has started: its start and each metric's value. */
  weeks: Record<string, string | number | null>[];
}

export interface EvidenceGapSummary {
  framework: string;
  version: string;
  controls: number;
  gaps: Record<string, number>;
}

export interface Dashboard {
  name: DashboardName;
  since: string;
  until: string;
  weeks: string[];
  group_by: string | null;
  total: DashboardGroup;
  groups: DashboardGroup[];
  notes: string[];
  extra: {
    evidence_gaps?: EvidenceGapSummary[];
    rule_coverage?: { rule_types: number; in_force: number; controls_without_evidence: number };
  };
}

export interface DashboardItem {
  kind: string;
  id: number;
  project: string;
  label: string;
  at?: string;
  url?: string | null;
  note?: string;
  severity?: string;
  /** Which part of the figure the item counts in, e.g. failed_deployments. */
  figure: string;
}

export interface DashboardQuery {
  since: string;
  until: string;
  groupBy: DashboardGrouping;
}

export function readDashboard(
  name: DashboardName,
  q: DashboardQuery,
  signal?: AbortSignal,
): Promise<Dashboard> {
  return getJson(
    `/api/v1/reports/dashboards/${name}`,
    { since: q.since, until: q.until, group_by: q.groupBy || null },
    signal,
  );
}

export function dashboardItems(
  name: DashboardName,
  q: DashboardQuery,
  group: string,
  metric: string,
  week: string | null,
  signal?: AbortSignal,
): Promise<{ items: DashboardItem[]; truncated: boolean }> {
  return getJson(
    `/api/v1/reports/dashboards/${name}/items`,
    { since: q.since, until: q.until, group_by: q.groupBy || null, group, metric, week },
    signal,
  );
}

export interface DashboardDefinition {
  name: DashboardName;
  metrics: { key: string; label: string; unit: string; formula: string }[];
}

/** Each dashboard's figures and how each is calculated, without any data. */
export function listDashboardDefinitions(signal?: AbortSignal): Promise<DashboardDefinition[]> {
  return getJson("/api/v1/reports/dashboards", undefined, signal);
}
