/**
 * Administrator settings. Secrets are write-only: the API reports
 * them as "configured" or "not_set" and never returns their values.
 */

import { ApiError, getJson } from "./client";
import { sendJson } from "./send";

/** Where a section's configuration comes from; deployment configuration is read-only here. */
export type ConfigSource = "deployment" | "database";
export type SecretState = "configured" | "not_set";

export interface OidcConfig {
  source: ConfigSource;
  public_url: string;
  issuer: string;
  client_id: string;
  client_secret: SecretState;
  scopes: string;
  roles_claim: string;
  admin_groups: string[];
  analyst_groups: string[];
  auditor_groups: string[];
  /** Absent from older servers. */
  manager_groups?: string[];
  /** Absent from older servers. */
  finance_groups?: string[];
  redirect_uri: string;
  /** MFA at sign-in; absent from older servers. */
  preset?: OidcPreset;
  /** amr values that prove MFA, the preset's unless overridden. */
  mfa_amr?: string[];
  /** acr_values sent to ask for MFA; null sends none. */
  acr_values?: string | null;
  /** Built-in TOTP when MFA is required and the provider does not prove it. */
  totp_fallback?: boolean;
}

export type OidcPreset = "generic" | "okta" | "auth0";

export interface OidcUpdate {
  public_url: string;
  issuer: string;
  client_id: string;
  /** Null keeps the stored secret. */
  client_secret: string | null;
  clear_client_secret: boolean;
  scopes: string;
  roles_claim: string;
  admin_groups: string[];
  analyst_groups: string[];
  auditor_groups: string[];
  manager_groups: string[];
  finance_groups: string[];
  preset: OidcPreset;
  /** Empty takes the preset's. */
  mfa_amr: string[];
  acr_values: string;
  totp_fallback: boolean;
}

export interface OidcTestResult {
  ok: boolean;
  issuer: string | null;
  authorization_endpoint: string | null;
  scopes_supported: string[];
  error: string | null;
}

export interface GitLabConfig {
  source: ConfigSource;
  url: string;
  token: SecretState;
  timeout_seconds: number;
  sync_interval_minutes: number;
}

export interface GitLabUpdate {
  url: string;
  /** Null keeps the stored token. */
  token: string | null;
  timeout_seconds: number;
  sync_interval_minutes: number;
}

export type CheckStatus = "pass" | "warn" | "fail";

export interface GitLabTestResult {
  ok: boolean;
  version: string | null;
  user: { username: string; is_admin: boolean } | null;
  token_scopes: string[] | null;
  token_expires_at: string | null;
  checks: { name: string; status: CheckStatus; message: string }[];
  error: string | null;
}

/** ``GET /api/v1/settings``: effective configuration with secrets reported only as set or not. */
export interface SettingsInfo {
  version: string;
  logging: { level: string; format: string } | null;
  database: {
    host: string | null;
    port: number | null;
    name: string | null;
    user: string | null;
    ssl_mode: string | null;
    password: SecretState;
  } | null;
  gitlab: {
    source?: ConfigSource;
    url: string;
    token: SecretState;
    timeout_seconds: number;
    sync_interval_minutes?: number;
  } | null;
  authentication: {
    source?: ConfigSource;
    public_url: string;
    issuer: string;
    client_id: string;
    client_secret: SecretState;
    scopes: string;
    roles_claim: string;
    group_roles: Partial<Record<string, string[]>>;
    session_idle_minutes: number;
    session_lifetime_minutes: number;
  };
  /** Absent on servers that predate stored secrets. */
  secret_key?: SecretState;
}

const SETTINGS = "/api/v1/settings";
export const CALLBACK_PATH = "/api/v1/auth/callback";

/** Null when nothing is stored yet (404). */
async function getOrNull<T>(path: string, signal?: AbortSignal): Promise<T | null> {
  try {
    return await getJson<T>(path, undefined, signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

async function required<T>(pending: Promise<T | null>): Promise<T> {
  const result = await pending;
  if (result === null) throw new ApiError(204, "The API returned no content.");
  return result;
}

export function getOidcConfig(signal?: AbortSignal): Promise<OidcConfig | null> {
  return getOrNull<OidcConfig>(`${SETTINGS}/oidc`, signal);
}

export function testOidc(issuer: string, csrf: string): Promise<OidcTestResult> {
  return required(sendJson<OidcTestResult>("POST", `${SETTINGS}/oidc/test`, { issuer }, csrf));
}

export function saveOidc(update: OidcUpdate, csrf: string): Promise<OidcConfig> {
  return required(sendJson<OidcConfig>("PUT", `${SETTINGS}/oidc`, update, csrf));
}

/** GitHub sign-in (docs/SIGN_IN.md): an OAuth App, one organization, teams mapped to roles. */
export interface GitHubSignInConfig {
  source: ConfigSource;
  client_id: string;
  client_secret: SecretState;
  organization: string;
  admin_teams: string[];
  analyst_teams: string[];
  auditor_teams: string[];
  manager_teams: string[];
  finance_teams: string[];
  /** Register this as the OAuth App's authorization callback URL. */
  redirect_uri: string;
}

export interface GitHubSignInUpdate {
  client_id: string;
  /** Null keeps the stored secret; required the first time and when the client ID changes. */
  client_secret: string | null;
  organization: string;
  admin_teams: string[];
  analyst_teams: string[];
  auditor_teams: string[];
  manager_teams: string[];
  finance_teams: string[];
}

export function getGitHubSignIn(signal?: AbortSignal): Promise<GitHubSignInConfig | null> {
  return getOrNull<GitHubSignInConfig>(`${SETTINGS}/github-signin`, signal);
}

export function saveGitHubSignIn(
  update: GitHubSignInUpdate,
  csrf: string,
): Promise<GitHubSignInConfig> {
  return required(sendJson<GitHubSignInConfig>("PUT", `${SETTINGS}/github-signin`, update, csrf));
}

export async function removeGitHubSignIn(csrf: string): Promise<void> {
  await sendJson("DELETE", `${SETTINGS}/github-signin`, undefined, csrf);
}

export function getGitLabConfig(signal?: AbortSignal): Promise<GitLabConfig | null> {
  return getOrNull<GitLabConfig>(`${SETTINGS}/gitlab`, signal);
}

export function testGitLab(
  request: { url: string; token: string | null },
  csrf: string,
): Promise<GitLabTestResult> {
  return required(sendJson<GitLabTestResult>("POST", `${SETTINGS}/gitlab/test`, request, csrf));
}

export function saveGitLab(update: GitLabUpdate, csrf: string): Promise<GitLabConfig> {
  return required(sendJson<GitLabConfig>("PUT", `${SETTINGS}/gitlab`, update, csrf));
}

export async function disconnectGitLab(csrf: string): Promise<void> {
  await sendJson("DELETE", `${SETTINGS}/gitlab`, undefined, csrf);
}

export function getSettings(signal?: AbortSignal): Promise<SettingsInfo> {
  return getJson<SettingsInfo>(SETTINGS, undefined, signal);
}
