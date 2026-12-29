import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import {
  addBitbucketConnection,
  addConnection,
  addGitHubConnection,
  changeConnection,
  collectConnection,
  connectionName,
  fetchGitHubApps,
  forgetGitHubApp,
  listConnections,
  providerLabels,
  removeConnection,
  sourceLabels,
  startGitHubApp,
  testConnection,
  type Connection,
  type Diagnostics,
  type NewBitbucketConnection,
  type NewConnection,
  type NewGitHubConnection,
} from "../api/connections";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { FixesPanel } from "../connections/FixesPanel";
import { WebhookPanel } from "../connections/WebhookPanel";
import { freshnessColor, freshnessLabels } from "../freshness/status";
import { asApiError, Problems, Values } from "../settings/parts";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { Dialog } from "../ui/Dialog";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { Notice } from "../ui/Notice";
import { PageHeader } from "../ui/PageHeader";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const KINDS: { kind: string; label: string }[] = [
  { kind: "capabilities", label: "Capabilities" },
  { kind: "groups", label: "Groups" },
  { kind: "projects", label: "Projects" },
];

function failure(error: unknown): string[] {
  const apiError = asApiError(error);
  return [apiError.message, ...errorReasons(apiError)];
}

function interval(minutes: number): string {
  if (minutes === 0) return "Not scheduled";
  if (minutes % 60 === 0) return `Every ${String(minutes / 60)} h`;
  return `Every ${String(minutes)} min`;
}

function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

function NewConnectionForm({ onAdded }: { onAdded: (message: string) => void }) {
  const csrf = useCsrf();
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (name: string) => {
      const entry = data.get(name);
      return typeof entry === "string" ? entry.trim() : "";
    };
    const body: NewConnection = {
      name: text("name"),
      url: text("url"),
      token: text("token"),
      timeout_seconds: Number(text("timeout_seconds") || "15"),
      sync_interval_minutes: Number(text("sync_interval_minutes") || "360"),
      allow_private_network: data.get("allow_private_network") !== null,
    };
    const found: string[] = [];
    if (!body.url.startsWith("https://")) found.push("Enter the GitLab URL, starting https://.");
    if (!body.token) found.push("Enter a token with the read_api scope.");
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      const added = await addConnection(body, csrf);
      form.reset();
      onAdded(
        `${connectionName(added)} added. Test it, then collect it now or wait for its schedule.`,
      );
    } catch (error) {
      setProblems(failure(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      aria-label="Add a GitLab connection"
      noValidate
      className="card card-body mb-3 stack-3"
    >
      <h2 className="fw-semibold">Add a GitLab connection</h2>
      <Problems messages={problems} />
      <div className="d-grid gap-3 cols-sm-2">
        <label className="fw-medium">
          Name (optional)
          <input
            name="name"
            maxLength={200}
            placeholder="EU GitLab"
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          GitLab URL
          <input
            name="url"
            type="url"
            required
            placeholder="https://gitlab.example.com"
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium span-sm-2">
          Token (read_api)
          <input
            name="token"
            type="password"
            required
            autoComplete="off"
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Collect every (minutes, 0 for never)
          <input
            name="sync_interval_minutes"
            type="number"
            min={0}
            max={10080}
            defaultValue={360}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Timeout (seconds)
          <input
            name="timeout_seconds"
            type="number"
            min={1}
            max={120}
            defaultValue={15}
            className="form-control mt-1"
          />
        </label>
        <label className="d-flex align-items-center gap-2 fw-medium span-sm-2">
          <input name="allow_private_network" type="checkbox" />
          The host is on a private network (a self-managed GitLab)
        </label>
      </div>
      <p className="small text-secondary">
        The token is sealed in the database and never shown again. Baluarte only reads from GitLab.
        Hosts that resolve to loopback, link-local or cloud metadata addresses are always refused.
      </p>
      <button type="submit" disabled={saving} className="btn btn-primary">
        <Icon icon={ACTION_ICONS.add} size="md" inButton />
        {saving ? "Adding…" : "Add connection"}
      </button>
    </form>
  );
}

/** Post the App's manifest to github.com: a top-level form submission, so GitHub's page opens. */
function postManifest(action: string, manifest: string) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = action;
  const field = document.createElement("input");
  field.type = "hidden";
  field.name = "manifest";
  field.value = manifest;
  form.append(field);
  document.body.append(form);
  form.submit();
}

function NewGitHubForm({ onAdded }: { onAdded: (message: string) => void }) {
  const csrf = useCsrf();
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [kind, setKind] = useState<"app" | "token">("app");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (name: string) => {
      const entry = data.get(name);
      return typeof entry === "string" ? entry.trim() : "";
    };
    const organization = text("organization");
    const found: string[] = [];
    if (!organization) found.push("Enter the organization's name on github.com.");
    if (kind === "token" && !text("secret")) found.push("Enter a fine-grained token.");
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      if (kind === "app") {
        const started = await startGitHubApp(organization, text("app_name"), csrf);
        postManifest(started.action, started.manifest);
        return;
      }
      const body: NewGitHubConnection = {
        name: text("name"),
        organization,
        auth_kind: "token",
        secret: text("secret"),
        timeout_seconds: Number(text("timeout_seconds") || "15"),
        sync_interval_minutes: Number(text("sync_interval_minutes") || "360"),
      };
      const added = await addGitHubConnection(body, csrf);
      form.reset();
      onAdded(`${connectionName(added)} added. Collect it now or wait for its schedule.`);
    } catch (error) {
      setProblems(failure(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      aria-label="Add a GitHub organization"
      noValidate
      className="card card-body mb-3 stack-3"
    >
      <h2 className="fw-semibold">Add a GitHub organization</h2>
      <Problems messages={problems} />
      <div className="d-grid gap-3 cols-sm-2">
        <label className="fw-medium">
          Organization on github.com
          <input
            name="organization"
            required
            maxLength={39}
            placeholder="acme"
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Read it with
          <select
            name="auth_kind"
            className="form-select mt-1"
            value={kind}
            onChange={(event) => setKind(event.target.value === "token" ? "token" : "app")}
          >
            <option value="app">A GitHub App Baluarte creates (recommended)</option>
            <option value="token">A fine-grained personal access token</option>
          </select>
        </label>
        {kind === "app" ? (
          <label className="fw-medium span-sm-2">
            App name (optional)
            <input
              name="app_name"
              maxLength={34}
              placeholder="Baluarte and the organization's name"
              className="form-control mt-1"
            />
            <span className="form-hint">
              Unique on GitHub, at most 34 characters. You can change it on GitHub's page too.
            </span>
          </label>
        ) : (
          <>
            <label className="fw-medium">
              Name (optional)
              <input name="name" maxLength={200} className="form-control mt-1" />
            </label>
            <label className="fw-medium">
              Token
              <input
                name="secret"
                type="password"
                autoComplete="off"
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Collect every (minutes, 0 for never)
              <input
                name="sync_interval_minutes"
                type="number"
                min={0}
                max={10080}
                defaultValue={360}
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Timeout (seconds)
              <input
                name="timeout_seconds"
                type="number"
                min={1}
                max={120}
                defaultValue={15}
                className="form-control mt-1"
              />
            </label>
          </>
        )}
      </div>
      {kind === "app" ? (
        <p className="small text-secondary">
          GitHub opens with the App filled in: private to the organization, read access only, no
          webhook. Create it there, then install it. Its private key goes from GitHub straight into
          Baluarte, sealed, and is never shown. You need to be an owner of the organization.
        </p>
      ) : (
        <p className="small text-secondary">
          Grant read access only: organization members and administration, and repository
          administration, contents, metadata, pull requests, actions, deployments and issues. The
          token is sealed in the database and never shown again. Baluarte only reads from GitHub.
        </p>
      )}
      <button type="submit" disabled={saving} className="btn btn-primary">
        {kind === "app"
          ? saving
            ? "Opening GitHub…"
            : "Create the App on GitHub"
          : saving
            ? "Adding…"
            : "Add organization"}
      </button>
    </form>
  );
}

function NewBitbucketForm({ onAdded }: { onAdded: (message: string) => void }) {
  const csrf = useCsrf();
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (name: string) => {
      const entry = data.get(name);
      return typeof entry === "string" ? entry.trim() : "";
    };
    const found: string[] = [];
    if (!text("workspace")) found.push("Enter the workspace's name on bitbucket.org.");
    if (!text("email").includes("@"))
      found.push("Enter the e-mail address of the token's account.");
    if (!text("token")) found.push("Enter the API token.");
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      const body: NewBitbucketConnection = {
        name: text("name"),
        workspace: text("workspace"),
        email: text("email"),
        token: text("token"),
        timeout_seconds: Number(text("timeout_seconds") || "15"),
        sync_interval_minutes: Number(text("sync_interval_minutes") || "360"),
      };
      const added = await addBitbucketConnection(body, csrf);
      form.reset();
      onAdded(`${connectionName(added)} added. Collect it now or wait for its schedule.`);
    } catch (error) {
      setProblems(failure(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      aria-label="Add a Bitbucket workspace"
      noValidate
      className="card card-body mb-3 stack-3"
    >
      <h2 className="fw-semibold">Add a Bitbucket workspace</h2>
      <Problems messages={problems} />
      <div className="d-grid gap-3 cols-sm-2">
        <label className="fw-medium">
          Workspace on bitbucket.org
          <input
            name="workspace"
            required
            maxLength={62}
            placeholder="acme"
            className="form-control mt-1"
          />
          <span className="form-hint">As in bitbucket.org/acme.</span>
        </label>
        <label className="fw-medium">
          Name (optional)
          <input name="name" maxLength={200} className="form-control mt-1" />
        </label>
        <label className="fw-medium">
          E-mail address of the token&apos;s account
          <input
            name="email"
            type="email"
            autoComplete="off"
            maxLength={320}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          API token
          <input name="token" type="password" autoComplete="off" className="form-control mt-1" />
        </label>
        <label className="fw-medium">
          Collect every (minutes, 0 for never)
          <input
            name="sync_interval_minutes"
            type="number"
            min={0}
            max={10080}
            defaultValue={360}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Timeout (seconds)
          <input
            name="timeout_seconds"
            type="number"
            min={1}
            max={120}
            defaultValue={15}
            className="form-control mt-1"
          />
        </label>
      </div>
      <p className="small text-secondary">
        Create the token at id.atlassian.com, under Security, API tokens: choose{" "}
        <em>Create API token with scopes</em>, then Bitbucket, and tick only the read scopes for
        user, workspace, project, repository, pull request and pipeline. The token and e-mail
        address are sealed in the database and never shown again. Baluarte only reads from
        Bitbucket.
      </p>
      <button type="submit" disabled={saving} className="btn btn-primary">
        {saving ? "Adding…" : "Add workspace"}
      </button>
    </form>
  );
}

function WaitingApps({ onChanged }: { onChanged: (message: string) => void }) {
  const csrf = useCsrf();
  const loaded = useLoad("github-apps", fetchGitHubApps);
  const [forgetting, setForgetting] = useState<number | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const apps = loaded.data ?? [];
  if (apps.length === 0) return null;

  async function forget(id: number) {
    try {
      await forgetGitHubApp(id, csrf);
      setForgetting(null);
      loaded.retry();
      onChanged("The App's key is forgotten. Delete the App on GitHub too.");
    } catch (error) {
      setProblems(failure(error));
    }
  }

  return (
    <section className="card card-body stack-3" aria-label="GitHub Apps waiting to be installed">
      <h2 className="fw-semibold">GitHub Apps waiting to be installed</h2>
      <Problems messages={problems} />
      {apps.map((app) => (
        <div key={app.id} className="d-flex flex-wrap align-items-center gap-2">
          <span className="me-auto">
            <strong>{app.slug}</strong> for {app.organization}, created {formatTime(app.created_at)}
          </span>
          {forgetting === app.id ? (
            <>
              <span className="small">Forget its key? The App stays on GitHub.</span>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={() => void forget(app.id)}
              >
                Forget
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setForgetting(null)}>
                Keep
              </button>
            </>
          ) : (
            <>
              <a className="btn btn-primary btn-sm" href={app.install_url}>
                Install on GitHub
              </a>
              <button type="button" className="btn btn-sm" onClick={() => setForgetting(app.id)}>
                Forget…
              </button>
            </>
          )}
        </div>
      ))}
    </section>
  );
}

function DiagnosticsResult({ report }: { report: Diagnostics }) {
  const tone =
    report.status === "ok" ? "success" : report.status === "warning" ? "warning" : "danger";
  return (
    <Notice
      tone={tone}
      role="status"
      title={`Test ${report.status === "ok" ? "passed" : report.status === "warning" ? "passed with warnings" : "failed"}${report.version ? ` (GitLab ${report.version})` : ""}`}
    >
      <ul className="mb-0">
        {report.checks.map((check) => (
          <li key={check.id}>{check.summary}</li>
        ))}
      </ul>
    </Notice>
  );
}

/** One sentence on whether the connection is working, and what to do when it is not. */
export function healthSentence(connection: Connection): string {
  if (connection.paused) return "Paused: nothing is collected until it is resumed.";
  const failed = KINDS.map(({ kind, label }) => ({
    label,
    entry: connection.collections[kind],
  })).find(({ entry }) => entry?.status === "failed");
  // Facts only: a provider that cannot be reached is retried on schedule, with nothing to do.
  if (failed) {
    const error = failed.entry?.last_run?.error;
    return `Showing the last values read. The last ${failed.label.toLowerCase()} collection did not finish${error ? `: ${error}` : ""}.`;
  }
  switch (connection.health) {
    case "fresh":
      return "Working: everything was collected on schedule.";
    case "never":
      return "Not collected yet: the first collection runs on schedule, or use Collect now.";
    case "stale":
    case "partial":
      return "Showing the last values read: some data is older than its schedule.";
    default:
      return "Status not known yet.";
  }
}

function PlanPanel({
  connection,
  busy,
  act,
  csrf,
}: {
  connection: Connection;
  busy: boolean;
  act: (run: () => Promise<string | null>) => Promise<void>;
  csrf: string;
}) {
  const paid = connection.paid_plan === true;
  return (
    <div className="border rounded p-3 stack-2">
      <h3 className="fs-4 fw-semibold mb-0">Bitbucket plan</h3>
      <p className="mb-0">
        {paid
          ? "An administrator acknowledged this workspace is on a paid plan, so required approvals are judged from its merge checks."
          : "Bitbucket does not report a workspace's plan, so Baluarte assumes Free. On Free, merge checks only warn, so required approvals show as unsupported."}
      </p>
      <p className="small text-secondary mb-0">
        On a paid plan (Standard or Premium), approvals count only when the branch restriction{" "}
        <em>Prevent a merge with unresolved merge checks</em> is on.
      </p>
      <div>
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={() =>
            void act(async () => {
              await changeConnection(connection.id, { paid_plan: !paid }, csrf);
              return paid
                ? "Free plan assumed again; the rules are judged again shortly."
                : "Paid plan acknowledged; the rules are judged again shortly.";
            })
          }
        >
          {paid ? "Withdraw the paid-plan acknowledgement" : "Acknowledge a paid plan"}
        </button>
      </div>
    </div>
  );
}

function ConnectionCard({
  connection,
  manage,
  onChanged,
}: {
  connection: Connection;
  manage: boolean;
  onChanged: (message: string) => void;
}) {
  const csrf = useCsrf();
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<Diagnostics | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const title = connectionName(connection);

  async function act(run: () => Promise<string | null>) {
    setBusy(true);
    setProblems([]);
    try {
      const message = await run();
      if (message) onChanged(message);
    } catch (error) {
      setProblems(failure(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label={title} className="card card-body mb-3 stack-3">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h2 className="fw-semibold mb-0">{title}</h2>
        <Badge tone={freshnessColor[connection.health]}>{freshnessLabels[connection.health]}</Badge>
        <Badge tone="secondary">{providerLabels[connection.provider] ?? connection.provider}</Badge>
        {connection.primary && <Badge tone="info">Primary</Badge>}
        {connection.paused && <Badge tone="warning">Paused</Badge>}
      </div>
      <p className="mb-0">{healthSentence(connection)}</p>
      <Problems messages={problems} />
      <details>
        <summary className="text-secondary">Details</summary>
        <div className="stack-3 mt-2">
          <Values
            rows={[
              ["URL", <span className="text-break">{connection.url}</span>],
              ["Settings", sourceLabels[connection.source]],
              [
                connection.auth_kind === "app" ? "GitHub App" : "Token",
                connection.auth_kind === "app"
                  ? `App ${String(connection.app_id)}, installation ${String(connection.installation_id)}`
                  : connection.token === "configured"
                    ? "Stored"
                    : "Not set",
              ],
              [
                "Collection",
                connection.paused ? "Paused" : interval(connection.sync_interval_minutes),
              ],
              [
                providerLabels[connection.provider] ?? "Provider",
                connection.version
                  ? `${connection.version}${connection.edition ? ` (${connection.edition})` : ""}`
                  : "Not detected yet",
              ],
              ...(connection.allow_private_network
                ? ([["Network", "Private network allowed"]] as [string, string][])
                : []),
              ...(connection.provider === "bitbucket"
                ? ([
                    [
                      "Plan",
                      connection.paid_plan
                        ? "Paid plan (acknowledged by an administrator)"
                        : "Free (assumed)",
                    ],
                  ] as [string, string][])
                : []),
            ]}
          />
          <dl className="row g-2 mb-1">
            {KINDS.map(({ kind, label }) => {
              const entry = connection.collections[kind];
              if (!entry) return null;
              return (
                <div key={kind} className="col-sm-4">
                  <div className="border rounded p-2 h-100">
                    <dt className="fw-medium">{label}</dt>
                    <dd>
                      {freshnessLabels[entry.status]}
                      {entry.running && " (collecting now)"}
                    </dd>
                    <dd className="text-secondary">
                      Last success: {formatTime(entry.last_success_at)}
                    </dd>
                    {entry.last_run?.error && entry.last_run.status !== "succeeded" && (
                      <dd className="mt-1 text-break">{entry.last_run.error}</dd>
                    )}
                  </div>
                </div>
              );
            })}
          </dl>
        </div>
      </details>
      {report && <DiagnosticsResult report={report} />}
      {manage && (connection.provider === "github" || connection.provider === "bitbucket") && (
        <WebhookPanel connectionId={connection.id} csrf={csrf} provider={connection.provider} />
      )}
      {manage && connection.provider === "bitbucket" && (
        <PlanPanel connection={connection} busy={busy} act={act} csrf={csrf} />
      )}
      {manage && connection.fixes && <FixesPanel kind="fixes" access={connection.fixes} />}
      {manage && connection.change_sets && (
        <FixesPanel kind="change_sets" access={connection.change_sets} />
      )}
      {manage && connection.label_plans && (
        <FixesPanel kind="label_plans" access={connection.label_plans} />
      )}
      {manage && (
        <div className="d-flex flex-wrap gap-2">
          {connection.provider === "gitlab" && (
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  setReport(await testConnection(connection.id, csrf));
                  return null;
                })
              }
            >
              Test connection
            </button>
          )}
          <button
            type="button"
            className="btn"
            disabled={busy || connection.paused}
            onClick={() =>
              void act(async () => {
                await collectConnection(connection.id, csrf);
                return `Collection of ${title} queued.`;
              })
            }
          >
            Collect now
          </button>
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() =>
              void act(async () => {
                await changeConnection(connection.id, { paused: !connection.paused }, csrf);
                return connection.paused ? `${title} resumed.` : `${title} paused.`;
              })
            }
          >
            {connection.paused ? "Resume" : "Pause"}
          </button>
          {!connection.primary && (
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() => setConfirmRemove(true)}
            >
              <Icon icon={ACTION_ICONS.remove} size="md" inButton />
              Remove
            </button>
          )}
        </div>
      )}
      {connection.primary && manage && (
        <p className="small text-secondary mb-0">
          This connection&apos;s URL, token and schedule are changed on the{" "}
          <Link to="/settings">Settings page</Link>
          {connection.source === "deployment" ? " or in the deployment" : ""}.
        </p>
      )}
      <Dialog
        open={confirmRemove}
        title={`Remove ${title}?`}
        onClose={() => setConfirmRemove(false)}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setConfirmRemove(false)}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-danger"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await removeConnection(connection.id, csrf);
                  setConfirmRemove(false);
                  return `${title} removed. Its inventory and evidence are kept.`;
                })
              }
            >
              Remove connection
            </button>
          </>
        }
      >
        <p>
          Baluarte stops collecting {connection.url} and forgets its token. Its inventory, findings
          and evidence stay. Adding the same URL again restores it.
        </p>
      </Dialog>
    </section>
  );
}

export function ConnectionsPage() {
  const { session } = useAuth();
  const manage =
    session.status === "signed_in" && session.user.permissions.includes("settings:manage");
  const [message, setMessage] = useState<string | null>(null);
  const loaded = useLoad("connections", listConnections);

  function changed(text: string) {
    setMessage(text);
    loaded.retry();
  }

  return (
    <div className="stack-3">
      <PageHeader
        title="Connections"
        subtitle="The GitLab deployments, GitHub organizations and Bitbucket workspaces Baluarte reads, and their health."
      />
      {message && (
        <Notice tone="success" role="status">
          {message}
        </Notice>
      )}
      {loaded.loading && <Loading label="Loading connections…" />}
      {loaded.error && <ErrorMessage error={loaded.error} retry={loaded.retry} />}
      {loaded.data?.connections.length === 0 && (
        <EmptyState title="No connections yet">
          Set the primary GitLab connection on the Settings page, or add one below.
        </EmptyState>
      )}
      {loaded.data?.connections.map((connection) => (
        <ConnectionCard
          key={connection.id}
          connection={connection}
          manage={manage}
          onChanged={changed}
        />
      ))}
      {manage && <NewConnectionForm onAdded={changed} />}
      {manage && <WaitingApps onChanged={changed} />}
      {manage && <NewGitHubForm onAdded={changed} />}
      {manage && <NewBitbucketForm onAdded={changed} />}
    </div>
  );
}
