import { useId, useState, type ChangeEvent, type FormEvent } from "react";
import { Link } from "react-router";

import {
  getGitHubSignIn,
  removeGitHubSignIn,
  saveGitHubSignIn,
  type GitHubSignInConfig,
} from "../api/settings";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { parseGroups } from "./format";
import {
  asApiError,
  cardClass,
  CopyValue,
  DeploymentNotice,
  errorClass,
  groupList,
  noteClass,
  Problems,
  SecretKeyNotice,
  secretLabel,
  Values,
} from "./parts";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const CALLBACK_PATH = "/api/v1/auth/github/callback";
const ROLES = [
  ["admin_teams", "Admin teams"],
  ["analyst_teams", "Analyst teams"],
  ["auditor_teams", "Auditor teams"],
  ["manager_teams", "Manager teams"],
  ["finance_teams", "Finance teams"],
] as const;

type TeamField = (typeof ROLES)[number][0];
type Fields = Record<"client_id" | "client_secret" | "organization" | TeamField, string>;

function initialFields(config: GitHubSignInConfig | null): Fields {
  return {
    client_id: config?.client_id ?? "",
    client_secret: "",
    organization: config?.organization ?? "",
    admin_teams: config?.admin_teams.join("\n") ?? "",
    analyst_teams: config?.analyst_teams.join("\n") ?? "",
    auditor_teams: config?.auditor_teams.join("\n") ?? "",
    manager_teams: config?.manager_teams.join("\n") ?? "",
    finance_teams: config?.finance_teams.join("\n") ?? "",
  };
}

function problems(fields: Fields, secretNeeded: boolean): string[] {
  const found: string[] = [];
  if (!fields.organization.trim()) found.push("Enter the organization people must belong to.");
  if (!fields.client_id.trim()) found.push("Enter the OAuth App's client ID.");
  if (secretNeeded && !fields.client_secret) found.push("Enter the OAuth App's client secret.");
  if (ROLES.every(([name]) => parseGroups(fields[name]).length === 0)) {
    found.push("Map at least one team to a role, or nobody can sign in.");
  }
  return found;
}

/** Settings → GitHub sign-in: people in the organization's mapped teams sign in with GitHub. */
export function GitHubSignInCard({
  csrf,
  secretKey,
  publicUrl,
}: {
  csrf: string;
  secretKey: boolean | null;
  publicUrl: string | undefined;
}) {
  const id = useId();
  const [version, setVersion] = useState(0);
  const loaded = useLoad(`settings-github-signin#${String(version)}`, (signal) =>
    getGitHubSignIn(signal),
  );
  const [editing, setEditing] = useState(false);
  const [confirmOff, setConfirmOff] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  function reload(message: string) {
    setEditing(false);
    setConfirmOff(false);
    setSaved(message);
    setVersion((value) => value + 1);
  }

  async function turnOff() {
    setFailure(null);
    try {
      await removeGitHubSignIn(csrf);
      reload("GitHub sign-in is off. People can no longer sign in with GitHub.");
    } catch (error) {
      setFailure(asApiError(error).message);
    }
  }

  const callback = `${publicUrl ?? window.location.origin}${CALLBACK_PATH}`;
  let body;
  if (loaded.error) {
    body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  } else if (loaded.loading || loaded.data === undefined) {
    body = <p className="text-secondary">Loading GitHub sign-in…</p>;
  } else {
    const config = loaded.data;
    const deployment = config?.source === "deployment";
    if (editing && !deployment) {
      body = (
        <GitHubSignInForm
          csrf={csrf}
          config={config}
          callback={config?.redirect_uri ?? callback}
          canStoreSecret={secretKey !== false}
          onSaved={() => {
            reload(
              "GitHub sign-in saved. The sign-in page now offers Sign in with GitHub; test it in another window before signing out here.",
            );
          }}
          onCancel={() => {
            setEditing(false);
          }}
        />
      );
    } else {
      body = (
        <>
          {deployment && <DeploymentNotice what="GitHub sign-in" />}
          {config ? (
            <Values
              rows={[
                ["Organization", config.organization],
                ["Client ID", config.client_id],
                ["Client secret", secretLabel(config.client_secret)],
                ["Callback URL", config.redirect_uri],
                ...ROLES.map(([name, label]): [string, ReturnType<typeof groupList>] => [
                  label,
                  groupList(config[name]),
                ]),
              ]}
            />
          ) : (
            <p>
              Let members of a GitHub organization sign in with their GitHub account. Roles come
              from the organization&apos;s teams. You need a GitHub OAuth App first; see{" "}
              <Link to="/help/github-sign-in">Setting up GitHub sign-in</Link>.
            </p>
          )}
          {failure && (
            <p role="alert" className={errorClass}>
              {failure}
            </p>
          )}
          {confirmOff ? (
            <div className={noteClass}>
              <p className="fw-medium">Turn off GitHub sign-in?</p>
              <p className="mt-1">
                People who sign in with GitHub will no longer be able to. Their sessions end when
                they expire. The OAuth App on GitHub is not changed.
              </p>
              <div className="d-flex gap-2 mt-2">
                <button type="button" onClick={() => void turnOff()} className="btn btn-danger">
                  Turn off
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmOff(false);
                  }}
                  className="btn"
                >
                  Keep it on
                </button>
              </div>
            </div>
          ) : (
            !deployment && (
              <div className="d-flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setSaved(null);
                    setEditing(true);
                  }}
                  className="btn btn-primary"
                >
                  {config ? "Edit GitHub sign-in" : "Set up GitHub sign-in"}
                </button>
                {config && (
                  <button
                    type="button"
                    onClick={() => {
                      setSaved(null);
                      setConfirmOff(true);
                    }}
                    className="btn"
                  >
                    Turn off
                  </button>
                )}
              </div>
            )
          )}
        </>
      );
    }
  }

  return (
    <section aria-labelledby={`${id}-heading`} className={cardClass}>
      <h3 id={`${id}-heading`} className="card-title">
        GitHub sign-in
      </h3>
      {saved && (
        <p role="status" className="alert alert-success text-body">
          {saved}
        </p>
      )}
      {body}
    </section>
  );
}

function GitHubSignInForm({
  csrf,
  config,
  callback,
  canStoreSecret,
  onSaved,
  onCancel,
}: {
  csrf: string;
  config: GitHubSignInConfig | null;
  callback: string;
  canStoreSecret: boolean;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [fields, setFields] = useState<Fields>(() => initialFields(config));
  const [shown, setShown] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const secretStored = config?.client_secret === "configured";
  const secretNeeded = !secretStored || fields.client_id.trim() !== config?.client_id;

  function change(event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) {
    const { name, value } = event.target;
    setFields((current) => ({ ...current, [name]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = problems(fields, secretNeeded);
    setShown(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      await saveGitHubSignIn(
        {
          client_id: fields.client_id.trim(),
          client_secret: fields.client_secret || null,
          organization: fields.organization.trim(),
          admin_teams: parseGroups(fields.admin_teams),
          analyst_teams: parseGroups(fields.analyst_teams),
          auditor_teams: parseGroups(fields.auditor_teams),
          manager_teams: parseGroups(fields.manager_teams),
          finance_teams: parseGroups(fields.finance_teams),
        },
        csrf,
      );
      onSaved();
    } catch (error) {
      setShown([asApiError(error).message]);
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="stack-3">
      <Problems messages={shown} />
      {!canStoreSecret && <SecretKeyNotice />}
      <p className="small text-secondary">
        Create an OAuth App in the organization&apos;s settings on GitHub (Developer settings →
        OAuth Apps), with this callback URL. The{" "}
        <Link to="/help/github-sign-in">step-by-step guide</Link> has every field.
      </p>
      <CopyValue label="Authorization callback URL" value={callback} />

      <label className="d-block fw-medium">
        Organization
        <input
          name="organization"
          value={fields.organization}
          onChange={change}
          autoComplete="off"
          placeholder="your-org"
          aria-describedby={`${id}-org-help`}
          className="form-control mt-1"
        />
      </label>
      <p id={`${id}-org-help`} className="small text-secondary">
        The organization&apos;s login, as in github.com/your-org. Only its members can sign in.
      </p>

      <label className="d-block fw-medium">
        Client ID
        <input
          name="client_id"
          value={fields.client_id}
          onChange={change}
          autoComplete="off"
          className="form-control mt-1"
        />
      </label>

      <label className="d-block fw-medium">
        Client secret
        <input
          name="client_secret"
          type="password"
          value={fields.client_secret}
          onChange={change}
          autoComplete="new-password"
          disabled={!canStoreSecret}
          aria-describedby={`${id}-secret-help`}
          className="form-control mt-1"
        />
      </label>
      <p id={`${id}-secret-help`} className="small text-secondary">
        {secretStored
          ? "A secret is stored and is never shown. Leave this blank to keep it, or enter a new one to replace it. A new client ID needs its secret."
          : "Generated on the OAuth App's page on GitHub. It is stored encrypted and never shown again."}
      </p>

      <fieldset className="rounded border p-3 stack-3">
        <legend className="px-1 fw-medium">Roles from organization teams</legend>
        <p className="small text-secondary">
          One team per line, by its slug as in github.com/orgs/your-org/teams/team-slug. A person
          gets every role whose teams they are in; people in none of these teams cannot sign in.
        </p>
        {ROLES.map(([name, label]) => (
          <label key={name} className="d-block fw-medium">
            {label}
            <textarea
              name={name}
              rows={2}
              value={fields[name]}
              onChange={change}
              className="form-control mt-1"
            />
          </label>
        ))}
      </fieldset>

      <div className="d-flex gap-2">
        <button type="submit" disabled={saving} className="btn btn-primary">
          <Icon icon={ACTION_ICONS.save} size="md" inButton />
          {saving ? "Saving…" : "Save GitHub sign-in"}
        </button>
        <button type="button" onClick={onCancel} className="btn">
          Cancel
        </button>
      </div>
    </form>
  );
}
