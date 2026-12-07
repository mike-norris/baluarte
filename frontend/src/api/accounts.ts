/** Managing local accounts (docs/SIGN_IN.md): deployment administrators only. */

import { getJson } from "./client";
import { postJson, sendJson } from "./send";
import type { WorkspaceRole } from "./workspace";

const ACCOUNTS = "/api/v1/accounts";

/** Roles by workspace slug. */
export type RoleMap = Record<string, WorkspaceRole[]>;

export interface Account {
  user_id: number;
  username: string;
  display_name: string | null;
  email: string | null;
  builtin: boolean;
  disabled: boolean;
  /** Still to choose their own password: new, or reset by an administrator. */
  must_change_password: boolean;
  locked: boolean;
  mfa_enrolled: boolean;
  roles: RoleMap;
  created_at: string;
  last_login_at: string | null;
}

export interface AccountList {
  accounts: Account[];
  /** A sign-in provider maps a group to the administrator role, so the last local one may go. */
  provider_admins: boolean;
}

export interface NewAccount {
  username: string;
  display_name: string | null;
  email: string | null;
  /** Temporary: the person chooses their own at their first sign-in. */
  password: string;
  roles: RoleMap;
}

export interface AccountChange {
  display_name?: string | null;
  email?: string | null;
  roles?: RoleMap;
}

export function listAccounts(signal?: AbortSignal): Promise<AccountList> {
  return getJson(ACCOUNTS, undefined, signal);
}

export function createAccount(account: NewAccount, csrf: string): Promise<Account> {
  return postJson(ACCOUNTS, account, csrf);
}

export function updateAccount(id: number, change: AccountChange, csrf: string): Promise<Account> {
  return sendJson<Account>("PATCH", `${ACCOUNTS}/${String(id)}`, change, csrf) as Promise<Account>;
}

export async function resetAccountPassword(
  id: number,
  password: string,
  csrf: string,
): Promise<void> {
  await sendJson<null>("POST", `${ACCOUNTS}/${String(id)}/password`, { password }, csrf);
}

export function setAccountEnabled(id: number, enabled: boolean, csrf: string): Promise<Account> {
  return postJson(`${ACCOUNTS}/${String(id)}/${enabled ? "enable" : "disable"}`, undefined, csrf);
}

export async function deleteAccount(id: number, csrf: string): Promise<void> {
  await sendJson<null>("DELETE", `${ACCOUNTS}/${String(id)}`, undefined, csrf);
}
