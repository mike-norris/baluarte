import { getJson } from "./client";

export interface SettingDifference {
  path: string;
  before: string | null;
  after: string | null;
}

export interface SettingDelivery {
  event: string;
  action: string | null;
  received_at: string;
}

export interface SettingChange {
  source: string;
  before_id: number;
  after_id: number;
  before_digest: string | null;
  after_digest: string | null;
  /** The change happened after this... */
  last_seen_at: string;
  /** ...and no later than this. */
  seen_at: string;
  differences: SettingDifference[];
  more: number;
  deliveries: SettingDelivery[];
}

/** Changes to a project's settings that Baluarte observed, newest first. */
export function getSettingsTimeline(
  gitlabId: number,
  signal: AbortSignal,
): Promise<{ items: SettingChange[] }> {
  return getJson(`/api/v1/gitlab/projects/${String(gitlabId)}/settings-timeline`, {}, signal);
}
