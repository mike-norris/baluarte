/** The sandbox (docs/SANDBOX.md): whether this deployment is one, and its personas. */

import { getJson } from "./client";

export type Environment = "live" | "sandbox";

export interface SandboxPersona {
  key: string;
  name: string;
  title: string;
  roles: string[];
  description: string;
}

export interface SandboxInfo {
  environment: "sandbox";
  banner: string;
  personas: SandboxPersona[];
}

let environment: Promise<Environment> | null = null;

/** The deployment's environment, from the public liveness probe; asked once per page load. */
export function loadEnvironment(): Promise<Environment> {
  environment ??= getJson<{ environment?: Environment }>("/api/v1/health").then(
    (health) => health.environment ?? "live",
    () => "live",
  );
  return environment;
}

/** For tests: forget the environment asked for. */
export function resetEnvironment(): void {
  environment = null;
}

export function getSandbox(): Promise<SandboxInfo> {
  return getJson<SandboxInfo>("/api/v1/auth/sandbox");
}

/** Sign in as a persona. The header is one a cross-site form cannot send. */
export async function signInAs(persona: string): Promise<void> {
  const response = await fetch("/api/v1/auth/sandbox/sign-in", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Baluarte-Sandbox": "1" },
    body: JSON.stringify({ persona }),
  });
  if (!response.ok) throw new Error(`Sign-in as ${persona} failed (${String(response.status)})`);
}
