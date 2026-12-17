import { useState, type FormEvent } from "react";

import {
  createAccount,
  deleteAccount,
  listAccounts,
  resetAccountPassword,
  setAccountEnabled,
  updateAccount,
  type Account,
  type RoleMap,
} from "../api/accounts";
import { useLoad } from "../api/useLoad";
import { listWorkspaces, type WorkspaceInfo, type WorkspaceRole } from "../api/workspace";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { fieldClass } from "../components/styles";
import { asApiError, errorClass, noteClass } from "../settings/parts";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { Dialog } from "../ui/Dialog";
import { EmptyState } from "../ui/EmptyState";
import { firstReason, SubmitButton } from "../ui/FormParts";
import { Offcanvas } from "../ui/Offcanvas";
import { PageHeader } from "../ui/PageHeader";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const ROLES: { role: WorkspaceRole; label: string }[] = [
  { role: "admin", label: "Administrator" },
  { role: "analyst", label: "Analyst" },
  { role: "auditor", label: "Auditor" },
  { role: "manager", label: "Manager" },
  { role: "finance", label: "Finance" },
];
// Everything these roles allow, administrators already may. Finance is never included (ADR-0020).
const INCLUDED_IN_ADMIN: readonly WorkspaceRole[] = ["analyst", "auditor", "manager"];
const LABEL = Object.fromEntries(ROLES.map(({ role, label }) => [role, label])) as Record<
  WorkspaceRole,
  string
>;
const PASSWORD_RULE =
  "At least 12 characters, not a common password and not containing the username.";

function who(account: Account): string {
  return account.display_name && account.display_name !== account.username
    ? `${account.display_name} (${account.username})`
    : account.username;
}

function countRoles(roles: RoleMap): number {
  return Object.values(roles).reduce((total, held) => total + held.length, 0);
}

function RoleList({ roles, workspaces }: { roles: RoleMap; workspaces: WorkspaceInfo[] }) {
  const named = workspaces.filter((workspace) => (roles[workspace.slug] ?? []).length > 0);
  if (named.length === 0) return <span className="text-secondary">No role: cannot sign in</span>;
  return (
    <ul className="list-unstyled mb-0">
      {named.map((workspace) => (
        <li key={workspace.slug}>
          {workspaces.length > 1 && <span className="text-secondary">{workspace.name}: </span>}
          {(roles[workspace.slug] ?? []).map((role) => LABEL[role]).join(", ")}
        </li>
      ))}
    </ul>
  );
}

/** One fieldset of role checkboxes per workspace. */
function RoleFields({
  roles,
  workspaces,
  onChange,
}: {
  roles: RoleMap;
  workspaces: WorkspaceInfo[];
  onChange: (roles: RoleMap) => void;
}) {
  function toggle(slug: string, role: WorkspaceRole, on: boolean) {
    const held = new Set(roles[slug] ?? []);
    if (on) held.add(role);
    else held.delete(role);
    if (held.has("admin")) {
      for (const included of INCLUDED_IN_ADMIN) held.delete(included);
    }
    onChange({ ...roles, [slug]: ROLES.map((r) => r.role).filter((r) => held.has(r)) });
  }
  return (
    <>
      {workspaces.map((workspace) => (
        <fieldset key={workspace.slug} className="stack-1">
          <legend className="fw-medium fs-4 mb-1">
            {workspaces.length > 1 ? `Roles in ${workspace.name}` : "Roles"}
          </legend>
          <div className="d-flex flex-wrap gap-3">
            {ROLES.map(({ role, label }) => {
              const held = roles[workspace.slug] ?? [];
              const included = held.includes("admin") && INCLUDED_IN_ADMIN.includes(role);
              return (
                <label
                  key={role}
                  className={`d-flex align-items-center gap-2${included ? " text-secondary" : ""}`}
                  title={included ? "Included in Administrator" : undefined}
                >
                  <input
                    type="checkbox"
                    checked={included || held.includes(role)}
                    disabled={included}
                    onChange={(event) => {
                      toggle(workspace.slug, role, event.target.checked);
                    }}
                  />
                  {label}
                </label>
              );
            })}
          </div>
        </fieldset>
      ))}
      <p className="small text-secondary">
        Administrators of the default workspace manage settings and accounts. Administrator includes
        Analyst, Auditor and Manager, but not Finance. An account with no role cannot sign in.
      </p>
    </>
  );
}

function CreateForm({
  workspaces,
  csrf,
  onDone,
}: {
  workspaces: WorkspaceInfo[];
  csrf: string;
  onDone: (account: Account) => void;
}) {
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [roles, setRoles] = useState<RoleMap>({});
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const reason = firstReason([
    [username.trim() === "", "Enter a username."],
    [password.length < 12, "Enter a temporary password of at least 12 characters."],
    [countRoles(roles) === 0, "Give the account at least one role."],
  ]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      onDone(
        await createAccount(
          {
            username: username.trim(),
            display_name: displayName.trim() || null,
            email: email.trim() || null,
            password,
            roles,
          },
          csrf,
        ),
      );
    } catch (error) {
      setFailure(asApiError(error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="stack-3">
      <label className="d-block fw-medium">
        Username
        <input
          value={username}
          onChange={(event) => {
            setUsername(event.target.value);
          }}
          autoComplete="off"
          className={fieldClass}
        />
        <span className="d-block small text-secondary fw-normal">
          Letters, digits, dots, dashes and underscores. Case does not matter.
        </span>
      </label>
      <label className="d-block fw-medium">
        Name <span className="text-secondary fw-normal">(optional)</span>
        <input
          value={displayName}
          onChange={(event) => {
            setDisplayName(event.target.value);
          }}
          className={fieldClass}
        />
      </label>
      <label className="d-block fw-medium">
        E-mail <span className="text-secondary fw-normal">(optional)</span>
        <input
          type="email"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
          }}
          className={fieldClass}
        />
      </label>
      <label className="d-block fw-medium">
        Temporary password
        <input
          type="password"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
          }}
          autoComplete="new-password"
          className={fieldClass}
        />
        <span className="d-block small text-secondary fw-normal">
          {PASSWORD_RULE} Give it to the person yourself; they choose their own at their first
          sign-in.
        </span>
      </label>
      <RoleFields roles={roles} workspaces={workspaces} onChange={setRoles} />
      {failure && (
        <p role="alert" className={errorClass}>
          {failure}
        </p>
      )}
      <SubmitButton reason={reason} busy={busy}>
        Create the account
      </SubmitButton>
    </form>
  );
}

function EditForm({
  account,
  workspaces,
  csrf,
  onDone,
}: {
  account: Account;
  workspaces: WorkspaceInfo[];
  csrf: string;
  onDone: (account: Account) => void;
}) {
  const [displayName, setDisplayName] = useState(account.display_name ?? "");
  const [email, setEmail] = useState(account.email ?? "");
  const [roles, setRoles] = useState<RoleMap>(account.roles);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      onDone(
        await updateAccount(
          account.user_id,
          { display_name: displayName.trim() || null, email: email.trim() || null, roles },
          csrf,
        ),
      );
    } catch (error) {
      setFailure(asApiError(error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="stack-3">
      <label className="d-block fw-medium">
        Name
        <input
          value={displayName}
          onChange={(event) => {
            setDisplayName(event.target.value);
          }}
          className={fieldClass}
        />
      </label>
      <label className="d-block fw-medium">
        E-mail
        <input
          type="email"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value);
          }}
          className={fieldClass}
        />
      </label>
      <RoleFields roles={roles} workspaces={workspaces} onChange={setRoles} />
      <p className="small text-secondary">
        Changing the roles signs the person out, so the new ones apply at once.
      </p>
      {failure && (
        <p role="alert" className={errorClass}>
          {failure}
        </p>
      )}
      <SubmitButton reason={null} busy={busy}>
        Save the account
      </SubmitButton>
    </form>
  );
}

function ResetForm({
  account,
  csrf,
  onDone,
}: {
  account: Account;
  csrf: string;
  onDone: () => void;
}) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      await resetAccountPassword(account.user_id, password, csrf);
      onDone();
    } catch (error) {
      setFailure(asApiError(error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="stack-3">
      <p>
        {who(account)} is signed out and unlocked, and chooses a new password at their next sign-in.
      </p>
      <label className="d-block fw-medium">
        Temporary password
        <input
          type="password"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
          }}
          autoComplete="new-password"
          className={fieldClass}
        />
        <span className="d-block small text-secondary fw-normal">{PASSWORD_RULE}</span>
      </label>
      {failure && (
        <p role="alert" className={errorClass}>
          {failure}
        </p>
      )}
      <SubmitButton
        reason={password.length < 12 ? "Enter at least 12 characters." : null}
        busy={busy}
      >
        Reset the password
      </SubmitButton>
    </form>
  );
}

function Status({ account }: { account: Account }) {
  return (
    <div className="d-flex flex-wrap gap-1">
      {account.builtin && <Badge tone="warning">Built-in</Badge>}
      {account.disabled ? (
        <Badge tone="secondary">Disabled</Badge>
      ) : (
        <Badge tone="success">Enabled</Badge>
      )}
      {account.locked && <Badge tone="danger">Locked</Badge>}
      {account.must_change_password && (
        <Badge tone="info" title="Chooses their own password at their next sign-in">
          New password due
        </Badge>
      )}
      {account.mfa_enrolled && <Badge tone="primary">Authenticator</Badge>}
    </div>
  );
}

type Panel =
  | { kind: "create" }
  | { kind: "edit"; account: Account }
  | { kind: "reset"; account: Account }
  | { kind: "delete"; account: Account };

function AccountsContent({ csrf, self }: { csrf: string; self: number }) {
  const [version, setVersion] = useState(0);
  const accounts = useLoad(`accounts#${String(version)}`, (signal) => listAccounts(signal));
  const workspaces = useLoad("accounts-workspaces", (signal) => listWorkspaces(signal));
  const [panel, setPanel] = useState<Panel | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  function openPanel(next: Panel) {
    setDone(null);
    setPanel(next);
  }

  function closePanel() {
    setPanel(null);
  }

  function finish(message: string) {
    setPanel(null);
    setDone(message);
    setVersion((value) => value + 1);
  }

  async function act(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    setFailure(null);
    setDone(null);
    try {
      await work();
      finish(message);
    } catch (error) {
      setPanel(null);
      setFailure(asApiError(error).message);
    } finally {
      setBusy(false);
    }
  }

  const error = accounts.error ?? workspaces.error;
  if (error) {
    return (
      <ErrorMessage
        error={error}
        retry={() => {
          accounts.retry();
          workspaces.retry();
        }}
      />
    );
  }
  if (!accounts.data || !workspaces.data) {
    return (
      <p role="status" className="text-secondary">
        Loading accounts…
      </p>
    );
  }
  const list = accounts.data;
  const spaces = workspaces.data.workspaces;

  return (
    <>
      <div className="mb-3">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            openPanel({ kind: "create" });
          }}
        >
          Create an account
        </button>
      </div>
      {!list.provider_admins && (
        <p className="small text-secondary">
          The last enabled local administrator cannot be disabled, deleted or lose the role while no
          identity provider group is mapped to administrators, so there is always a way in.
        </p>
      )}
      {failure && (
        <p role="alert" className={errorClass}>
          {failure}
        </p>
      )}
      {done && (
        <p role="status" className="alert alert-success text-body">
          {done}
        </p>
      )}
      {list.accounts.length === 0 ? (
        <EmptyState title="No local accounts. Everyone signs in through single sign-on." />
      ) : (
        <div className="card">
          <div className="table-responsive">
            <table className="table table-vcenter card-table">
              <thead>
                <tr>
                  <th scope="col">Account</th>
                  <th scope="col">Roles</th>
                  <th scope="col">Status</th>
                  <th scope="col">Last sign-in</th>
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {list.accounts.map((account) => (
                  <tr key={account.user_id}>
                    <td>
                      {who(account)}
                      {account.user_id === self && <span className="text-secondary"> (you)</span>}
                      {account.email && <div className="small text-secondary">{account.email}</div>}
                    </td>
                    <td>
                      <RoleList roles={account.roles} workspaces={spaces} />
                    </td>
                    <td>
                      <Status account={account} />
                    </td>
                    <td>{account.last_login_at ? formatTime(account.last_login_at) : "Never"}</td>
                    <td className="text-end">
                      <div className="btn-list justify-content-end flex-nowrap">
                        <button
                          type="button"
                          className="btn btn-sm"
                          aria-label={`Edit ${who(account)}`}
                          onClick={() => {
                            openPanel({ kind: "edit", account });
                          }}
                        >
                          Edit
                        </button>
                        {account.user_id !== self && (
                          <>
                            <button
                              type="button"
                              className="btn btn-sm"
                              aria-label={`Reset ${who(account)}'s password`}
                              onClick={() => {
                                openPanel({ kind: "reset", account });
                              }}
                            >
                              Reset password
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm"
                              disabled={busy}
                              aria-label={`${account.disabled ? "Enable" : "Disable"} ${who(account)}`}
                              onClick={() =>
                                void act(
                                  () => setAccountEnabled(account.user_id, account.disabled, csrf),
                                  account.disabled
                                    ? `${who(account)} can sign in again.`
                                    : `${who(account)} is disabled and signed out.`,
                                )
                              }
                            >
                              {account.disabled ? "Enable" : "Disable"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-sm btn-ghost-danger"
                              aria-label={`Delete ${who(account)}`}
                              onClick={() => {
                                openPanel({ kind: "delete", account });
                              }}
                            >
                              Delete
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <Offcanvas
        open={panel?.kind === "create"}
        title="Create a local account"
        onClose={closePanel}
      >
        <CreateForm
          workspaces={spaces}
          csrf={csrf}
          onDone={(account) => {
            finish(
              `${who(account)} was created. Give them the temporary password; they choose their own at their first sign-in.`,
            );
          }}
        />
      </Offcanvas>
      <Offcanvas
        open={panel?.kind === "edit"}
        title={panel?.kind === "edit" ? `Edit ${who(panel.account)}` : ""}
        onClose={closePanel}
      >
        {panel?.kind === "edit" && (
          <EditForm
            account={panel.account}
            workspaces={spaces}
            csrf={csrf}
            onDone={(account) => {
              finish(`${who(account)} was saved.`);
            }}
          />
        )}
      </Offcanvas>
      <Dialog open={panel?.kind === "reset"} title="Reset the password" onClose={closePanel}>
        {panel?.kind === "reset" && (
          <ResetForm
            account={panel.account}
            csrf={csrf}
            onDone={() => {
              finish(
                `${who(panel.account)}'s password was reset. Give them the temporary password.`,
              );
            }}
          />
        )}
      </Dialog>
      <Dialog
        open={panel?.kind === "delete"}
        title="Delete the account"
        onClose={closePanel}
        footer={
          panel?.kind === "delete" && (
            <>
              <button type="button" className="btn" onClick={closePanel}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={busy}
                onClick={() =>
                  void act(
                    () => deleteAccount(panel.account.user_id, csrf),
                    `${who(panel.account)} was deleted.`,
                  )
                }
              >
                <Icon icon={ACTION_ICONS.delete} size="md" inButton />
                Delete {panel.account.username}
              </button>
            </>
          )
        }
      >
        {panel?.kind === "delete" && (
          <div className="stack-2">
            <p>
              {who(panel.account)} is signed out and can no longer sign in. This cannot be undone,
              but the username can be used for a new account.
            </p>
            <p className="text-secondary">
              Their audit events and the records they made keep their name. To stop someone signing
              in for a while, disable the account instead.
            </p>
            {panel.account.builtin && (
              <p className={noteClass}>
                The built-in admin account is never created again once deleted.
              </p>
            )}
          </div>
        )}
      </Dialog>
    </>
  );
}

export function AccountsPage() {
  const { session } = useAuth();
  const allowed =
    session.status === "signed_in" && session.user.permissions.includes("users:manage");

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Accounts"
        subtitle="Local accounts: usernames and passwords kept by Baluarte, and their roles."
      />
      {allowed ? (
        <AccountsContent csrf={session.user.csrf_token} self={session.user.user_id} />
      ) : (
        <p role="alert" className={errorClass}>
          Only administrators of the default workspace manage accounts.
        </p>
      )}
    </section>
  );
}
