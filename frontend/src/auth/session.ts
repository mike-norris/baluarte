/** Client for the API's session endpoints. The server enforces access; this only reflects it. */

import { choose, chosenWorkspace, scopeHeaders } from "../api/workspaceChoice";
export interface CurrentUser {
  /** The internal ID the audit log and exceptions name; the signed-in user's own. */
  user_id: number;
  subject: string;
  email: string | null;
  display_name: string | null;
  roles: string[];
  permissions: string[];
  session_expires_at: string;
  /** How a second factor was proven at sign-in; absent from older servers. */
  mfa_method?: "provider" | "totp" | "recovery" | null;
  csrf_token: string;
  /** The deployment runs in development mode; absent from older servers. */
  development_mode?: boolean;
  /** "sandbox" in the sandbox, where everything is fictional; absent from older servers. */
  environment?: "live" | "sandbox";
  /** The workspace this session works in, and every workspace the person has a role in. */
  workspace?: string | null;
  workspaces?: { slug: string; name: string; roles: string[] }[];
  /** Signed in with a local account's password; absent from older servers. */
  local_account?: boolean;
  /** For administrators: the built-in admin account can still sign in. */
  builtin_admin_enabled?: boolean | null;
}

/**
 * Whether the user must leave an item they proposed, requested or created for someone else to
 * decide. Development mode lets them decide it themselves; the API enforces the rule either way.
 */
export function leavesOwnToOthers(
  user: CurrentUser | null | undefined,
  proposerId: number | null | undefined,
): boolean {
  return user != null && proposerId === user.user_id && user.development_mode !== true;
}

export type Session =
  | { status: "loading" }
  | { status: "signed_in"; user: CurrentUser }
  | { status: "signed_out" }
  | { status: "not_configured" }
  | { status: "error" };

export async function fetchSession(signal?: AbortSignal): Promise<Session> {
  try {
    const response = await fetch("/api/v1/auth/me", {
      credentials: "same-origin",
      headers: { ...scopeHeaders(), Accept: "application/json" },
      signal: signal ?? null,
    });
    if (response.ok) {
      return { status: "signed_in", user: (await response.json()) as CurrentUser };
    }
    // The chosen workspace or connection is no longer open to this person: forget it and retry.
    if ((response.status === 403 || response.status === 404) && chosenWorkspace() !== null) {
      choose(null);
      return await fetchSession(signal);
    }
    if (response.status === 401) return { status: "signed_out" };
    if (response.status === 503) return { status: "not_configured" };
    return { status: "error" };
  } catch (error) {
    if (signal?.aborted) throw error;
    return { status: "error" };
  }
}

export async function signOut(csrfToken: string): Promise<void> {
  const response = await fetch("/api/v1/auth/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrfToken },
  });
  // 401 means the session had already ended, which is the outcome we wanted.
  if (!response.ok && response.status !== 401) {
    throw new Error(`Sign-out failed (${String(response.status)})`);
  }
}

/** A path within the app to return to; anything else, such as another site, means home. */
export function localPath(value: string | null): string {
  return value?.startsWith("/") && !value.startsWith("//") && !value.startsWith("/\\")
    ? value
    : "/";
}

/** The sign-in page, returning to ``returnTo`` afterwards. */
export function signInPage(returnTo: string): string {
  if (returnTo === "/" || returnTo.startsWith("/sign-in")) return "/sign-in";
  return `/sign-in?${new URLSearchParams({ return_to: returnTo }).toString()}`;
}

/** Full-page navigation to the API, which redirects to the identity provider. */
export function signInHref(returnTo: string, via: "provider" | "github" = "provider"): string {
  const path = returnTo.startsWith("/sign-in") ? "/" : returnTo;
  const start = via === "github" ? "/api/v1/auth/github/login" : "/api/v1/auth/login";
  return `${start}?${new URLSearchParams({ return_to: path }).toString()}`;
}

export function displayName(user: CurrentUser): string {
  return user.display_name ?? user.email ?? user.subject;
}
