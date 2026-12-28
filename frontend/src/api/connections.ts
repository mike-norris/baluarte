/** Connections: the GitLab deployments Baluarte collects from (roadmap M11.3). */

import { getJson } from "./client";
import type { Freshness, KindFreshness } from "./gitlab";
import { sendJson } from "./send";

export type ConnectionSource = "deployment" | "settings_page" | "connections_page";

/** Whether approved fixes (ADR-0027) or change sets (ADR-0028) can be applied. */
export interface GitHubFixes {
  /** BALUARTE_GITHUB_WRITES for fixes, BALUARTE_GITHUB_TEMPLATE_WRITES for change sets. */
  writes_enabled: boolean;
  /** Only GitHub App connections are written to. */
  app: boolean;
  /** The App's Administration permission as the last collection read it. */
  permission: "write" | "read" | "unknown";
  allowed: boolean;
}

export interface Connection {
  id: number;
  provider: string;
  name: string | null;
  url: string;
  /** Set in the deployment or on the Settings page. */
  primary: boolean;
  source: ConnectionSource;
  paused: boolean;
  token: "configured" | "not_set";
  timeout_seconds: number;
  sync_interval_minutes: number;
  allow_private_network: boolean;
  /** Bitbucket only: an administrator acknowledged the workspace is on a paid plan. */
  paid_plan?: boolean;
  /** ``token``, or for GitHub ``app`` (an App installation). */
  auth_kind?: "token" | "app";
  app_id?: number | null;
  installation_id?: number | null;
  version: string | null;
  edition: string | null;
  created_at: string;
  health: Freshness;
  collections: Record<string, KindFreshness>;
  /** GitHub connections only. */
  fixes?: GitHubFixes | null;
  change_sets?: GitHubFixes | null;
  label_plans?: GitHubFixes | null;
}

export interface NewConnection {
  name: string;
  url: string;
  token: string;
  timeout_seconds: number;
  sync_interval_minutes: number;
  allow_private_network: boolean;
}

/** A GitHub.com organization, read with a fine-grained token or a GitHub App installation. */
export interface NewGitHubConnection {
  name: string;
  organization: string;
  auth_kind: "token" | "app";
  /** The fine-grained token, or the App's private key (PEM). */
  secret: string;
  app_id?: number;
  installation_id?: number;
  timeout_seconds: number;
  sync_interval_minutes: number;
}

/** A Bitbucket Cloud workspace, read with an Atlassian API token and its account's e-mail. */
export interface NewBitbucketConnection {
  name: string;
  workspace: string;
  email: string;
  token: string;
  timeout_seconds: number;
  sync_interval_minutes: number;
}

export type ConnectionChange = Partial<Omit<NewConnection, "url">> & {
  paused?: boolean;
  paid_plan?: boolean;
};

export interface DiagnosticCheck {
  id: string;
  status: "ok" | "warning" | "failed" | "unknown";
  summary: string;
}

export interface Diagnostics {
  status: "ok" | "warning" | "failed";
  checked_at: string;
  gitlab_url: string | null;
  version: string | null;
  checks: DiagnosticCheck[];
}

export const sourceLabels: Record<ConnectionSource, string> = {
  deployment: "Set in the deployment",
  settings_page: "Set on the Settings page",
  connections_page: "Added here",
};

export const providerLabels: Record<string, string> = {
  gitlab: "GitLab",
  github: "GitHub",
  bitbucket: "Bitbucket",
};

export function connectionName(connection: Connection): string {
  if (connection.name) return connection.name;
  const url = new URL(connection.url);
  // A GitHub or Bitbucket connection is one organization or workspace on its site.
  return connection.provider === "gitlab" ? url.host : `${url.host}${url.pathname}`;
}

export function listConnections(signal?: AbortSignal): Promise<{ connections: Connection[] }> {
  return getJson("/api/v1/connections", undefined, signal);
}

export async function addConnection(body: NewConnection, csrf: string): Promise<Connection> {
  return (await sendJson<Connection>("POST", "/api/v1/connections", body, csrf)) as Connection;
}

export async function addGitHubConnection(
  body: NewGitHubConnection,
  csrf: string,
): Promise<Connection> {
  return (await sendJson<Connection>(
    "POST",
    "/api/v1/connections/github",
    body,
    csrf,
  )) as Connection;
}

export async function addBitbucketConnection(
  body: NewBitbucketConnection,
  csrf: string,
): Promise<Connection> {
  return (await sendJson<Connection>(
    "POST",
    "/api/v1/connections/bitbucket",
    body,
    csrf,
  )) as Connection;
}

export async function changeConnection(
  id: number,
  body: ConnectionChange,
  csrf: string,
): Promise<Connection> {
  return (await sendJson<Connection>(
    "PATCH",
    `/api/v1/connections/${String(id)}`,
    body,
    csrf,
  )) as Connection;
}

export async function removeConnection(id: number, csrf: string): Promise<void> {
  await sendJson("DELETE", `/api/v1/connections/${String(id)}`, undefined, csrf);
}

export async function testConnection(id: number, csrf: string): Promise<Diagnostics> {
  return (await sendJson<Diagnostics>(
    "POST",
    `/api/v1/connections/${String(id)}/diagnostics`,
    undefined,
    csrf,
  )) as Diagnostics;
}

export async function collectConnection(id: number, csrf: string): Promise<void> {
  await sendJson("POST", `/api/v1/connections/${String(id)}/collect`, undefined, csrf);
}

/** A delivery a GitHub connection's webhook accepted (roadmap M13.4b). */
export interface WebhookDelivery {
  delivery_id: string;
  event: string;
  action: string | null;
  repository_id: number | null;
  status: "queued" | "processed" | "ignored" | "failed";
  received_at: string;
  processed_at: string | null;
  error: string | null;
  /** Sent by GitHub directly, or pulled from the relay (M22.5). */
  via: "direct" | "relay";
}

/** Where deliveries wait outside the network, and how the last pulls went (M22.5). */
export interface WebhookRelay {
  url: string;
  created_by: string;
  created_at: string;
  last_pulled_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  waiting: number | null;
  pulled: number;
  refused: number;
  last_refused_at: string | null;
  last_refusal: string | null;
}

/** Shown once, when the pull token is generated. */
export interface WebhookRelaySet {
  url: string;
  pull_token: string | null;
  contract: string;
}

export interface WebhookRelayTest {
  ok: boolean;
  waiting: number | null;
  error: string | null;
}

export interface Webhook {
  configured: boolean;
  /** The payload URL to give GitHub. */
  url: string;
  /** The events to subscribe the webhook to. */
  events: string[];
  deliveries: WebhookDelivery[];
  /** Set when deliveries are pulled from a relay. */
  relay: WebhookRelay | null;
}

/** Shown once, when the secret is set or rotated. */
export interface WebhookSecret {
  url: string;
  secret: string;
  events: string[];
}

export function readWebhook(id: number, signal?: AbortSignal): Promise<Webhook> {
  return getJson(`/api/v1/connections/${String(id)}/webhook`, undefined, signal);
}

export async function setWebhook(id: number, csrf: string): Promise<WebhookSecret> {
  return (await sendJson<WebhookSecret>(
    "POST",
    `/api/v1/connections/${String(id)}/webhook`,
    undefined,
    csrf,
  )) as WebhookSecret;
}

export async function removeWebhook(id: number, csrf: string): Promise<void> {
  await sendJson("DELETE", `/api/v1/connections/${String(id)}/webhook`, undefined, csrf);
}

// The GitHub App, created and installed from Baluarte (roadmap M22.3).

export interface GitHubAppStarted {
  /** The github.com page to post the manifest to, as a form field named `manifest`. */
  action: string;
  manifest: string;
}

export interface GitHubApp {
  id: number;
  organization: string;
  app_id: number;
  slug: string;
  created_at: string;
  install_url: string;
}

export async function startGitHubApp(
  organization: string,
  name: string,
  csrf: string,
): Promise<GitHubAppStarted> {
  return (await sendJson<GitHubAppStarted>(
    "POST",
    "/api/v1/connections/github/app",
    { organization, name },
    csrf,
  )) as GitHubAppStarted;
}

export async function convertGitHubApp(
  code: string,
  state: string,
  csrf: string,
): Promise<GitHubApp> {
  return (await sendJson<GitHubApp>(
    "POST",
    "/api/v1/connections/github/app/conversion",
    { code, state },
    csrf,
  )) as GitHubApp;
}

export function fetchGitHubApps(): Promise<GitHubApp[]> {
  return getJson<GitHubApp[]>("/api/v1/connections/github/app");
}

export async function installGitHubApp(installationId: number, csrf: string): Promise<Connection> {
  return (await sendJson<Connection>(
    "POST",
    "/api/v1/connections/github/app/installation",
    { installation_id: installationId },
    csrf,
  )) as Connection;
}

export async function forgetGitHubApp(id: number, csrf: string): Promise<void> {
  await sendJson("DELETE", `/api/v1/connections/github/app/${String(id)}`, undefined, csrf);
}

export async function setRelay(
  id: number,
  url: string,
  newToken: boolean,
  csrf: string,
): Promise<WebhookRelaySet> {
  return (await sendJson<WebhookRelaySet>(
    "PUT",
    `/api/v1/connections/${String(id)}/webhook/relay`,
    { url, new_token: newToken },
    csrf,
  )) as WebhookRelaySet;
}

export async function testRelay(id: number, csrf: string): Promise<WebhookRelayTest> {
  return (await sendJson<WebhookRelayTest>(
    "POST",
    `/api/v1/connections/${String(id)}/webhook/relay/test`,
    undefined,
    csrf,
  )) as WebhookRelayTest;
}

export async function removeRelay(id: number, csrf: string): Promise<void> {
  await sendJson("DELETE", `/api/v1/connections/${String(id)}/webhook/relay`, undefined, csrf);
}
