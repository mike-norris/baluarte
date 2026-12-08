/** Local accounts: password sign-in and password changes (docs/SIGN_IN.md). */

import { ApiError, getJson } from "./client";
import { detailMessage, readDetail } from "./send";

export interface SignInMethods {
  /** An identity provider is configured: offer single sign-on. */
  provider: boolean;
  /** Local accounts can sign in. */
  local: boolean;
  /** GitHub sign-in is configured; absent on servers that predate it. */
  github?: boolean;
}

/** Where to go after a step of sign-in: the page asked for, the new password page or MFA. */
interface Next {
  next: string;
}

export interface PasswordStatus {
  username: string;
  csrf_token: string;
}

/** Servers that predate local accounts have no methods endpoint: only single sign-on. */
export async function getSignInMethods(signal?: AbortSignal): Promise<SignInMethods> {
  try {
    return await getJson<SignInMethods>("/api/v1/auth/methods", undefined, signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return { provider: true, local: false };
    throw error;
  }
}

/** POST without a session; the API's own message is kept, since it explains the refusal. */
async function post<T>(path: string, body: unknown, headers: Record<string, string>): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", "Content-Type": "application/json", ...headers },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The API could not be reached.");
  }
  if (!response.ok) {
    const message = detailMessage(await readDetail(response));
    throw new ApiError(
      response.status,
      message ?? `The API returned an error (${String(response.status)}).`,
    );
  }
  if (response.status === 204) return null as T;
  return (await response.json()) as T;
}

export async function signInLocally(
  username: string,
  password: string,
  returnTo: string,
): Promise<string> {
  const { next } = await post<Next>(
    "/api/v1/auth/local/login",
    { username, password, return_to: returnTo },
    // Proves the request came from this app, not a form on another site.
    { "X-Baluarte-Sign-In": "1" },
  );
  return next;
}

/** The sign-in waiting for a new password; 401 when there is none. */
export function getPasswordStatus(signal?: AbortSignal): Promise<PasswordStatus> {
  return getJson<PasswordStatus>("/api/v1/auth/local/password", undefined, signal);
}

export async function chooseNewPassword(
  password: string,
  returnTo: string,
  csrf: string,
): Promise<string> {
  const { next } = await post<Next>(
    "/api/v1/auth/local/password",
    { new_password: password, return_to: returnTo },
    { "X-CSRF-Token": csrf },
  );
  return next;
}

/** A signed-in local account's own password; ends its other sessions. */
export async function changeOwnPassword(
  current: string,
  password: string,
  csrf: string,
): Promise<void> {
  await post<null>(
    "/api/v1/auth/password",
    { current_password: current, new_password: password },
    { "X-CSRF-Token": csrf },
  );
}
