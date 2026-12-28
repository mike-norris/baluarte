import { useState, type ReactNode } from "react";
import { Link } from "react-router";

import {
  disconnectGitLab,
  getGitLabConfig,
  getOidcConfig,
  getSettings,
  type GitLabConfig,
  type OidcConfig,
  type SettingsInfo,
} from "../api/settings";
import { getGovernanceSettings, putGovernanceSettings } from "../api/policies";
import { useLoad } from "../api/useLoad";
import { AuditShippingCard } from "../compliance/AuditShippingCard";
import { ComplianceCard } from "../compliance/ComplianceCard";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { ChangeEvidenceCard } from "../settings/ChangeEvidenceCard";
import { CheckInCard } from "../settings/CheckInCard";
import { FindingDeadlinesCard } from "../settings/FindingDeadlinesCard";
import { LabelWriteTokenCard } from "../settings/LabelWriteTokenCard";
import { RemediationWriteTokenCard } from "../settings/RemediationWriteTokenCard";
import { TemplateWriteTokenCard } from "../settings/TemplateWriteTokenCard";
import { ManagerScopesCard } from "../settings/ManagerScopesCard";
import { MfaEnrollmentsCard } from "../settings/MfaEnrollmentsCard";
import { NotificationsCard } from "../settings/NotificationsCard";
import { TimeSettingsCard } from "../settings/TimeSettingsCard";
import { describeInterval, PRESETS } from "../settings/format";
import { GitHubSignInCard } from "../settings/GitHubSignInCard";
import { GitLabForm } from "../settings/GitLabForm";
import { OidcForm } from "../settings/OidcForm";
import {
  asApiError,
  cardClass,
  DeploymentNotice,
  errorClass,
  groupList,
  secretLabel,
  Values,
} from "../settings/parts";
import { PageHeader } from "../ui/PageHeader";
import { useDeviceClass } from "../ui/device";
import { EmptyState } from "../ui/EmptyState";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

function Loading({ what }: { what: string }) {
  return (
    <p role="status" className="text-secondary">
      Loading {what}…
    </p>
  );
}

function Card({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className={cardClass}>
      <h3 id={id} className="card-title">
        {title}
      </h3>
      {children}
    </section>
  );
}

function Saved({ message }: { message: string | null }) {
  return (
    <p role="status" className="text-success-emphasis">
      {message ?? ""}
    </p>
  );
}

function GitLabCard({ csrf, secretKey }: { csrf: string; secretKey: boolean | null }) {
  const { refresh } = useAuth();
  const [version, setVersion] = useState(0);
  const loaded = useLoad(`settings-gitlab#${String(version)}`, (signal) => getGitLabConfig(signal));
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  async function disconnect() {
    setFailure(null);
    try {
      await disconnectGitLab(csrf);
      setConfirming(false);
      setSaved("GitLab was disconnected. Collected data is kept.");
      setVersion((value) => value + 1);
    } catch (error) {
      const apiError = asApiError(error);
      setFailure(apiError.message);
      if (apiError.status === 401) void refresh();
    }
  }

  let body: ReactNode;
  if (loaded.error) {
    body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  } else if (loaded.loading || loaded.data === undefined) {
    body = <Loading what="the GitLab connection" />;
  } else {
    const config: GitLabConfig | null = loaded.data;
    const deployment = config?.source === "deployment";
    if (editing && !deployment) {
      body = (
        <GitLabForm
          csrf={csrf}
          config={config}
          secretKeyConfigured={secretKey}
          onSaved={() => {
            setEditing(false);
            setSaved("GitLab connection saved. The next collection uses it.");
            setVersion((value) => value + 1);
          }}
          onError={(error) => {
            if (error.status === 401) void refresh();
          }}
          onCancel={() => {
            setEditing(false);
          }}
        />
      );
    } else {
      body = (
        <>
          {deployment && <DeploymentNotice what="The GitLab connection" />}
          {config ? (
            <Values
              rows={[
                ["GitLab address", config.url],
                ["Access token", secretLabel(config.token)],
                ["Request timeout", `${String(config.timeout_seconds)} seconds`],
                ["Collection", describeInterval(config.sync_interval_minutes)],
              ]}
            />
          ) : (
            <p className="text-secondary">
              GitLab and GitHub connections are added and managed on the{" "}
              <Link to="/connections">Connections</Link> page.
            </p>
          )}
          {failure && (
            <p role="alert" className={errorClass}>
              {failure}
            </p>
          )}
          {!deployment && config && (
            <div className="d-flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  setSaved(null);
                  setEditing(true);
                }}
                className="btn btn-primary"
              >
                <Icon icon={ACTION_ICONS.edit} size="md" inButton />
                Edit connection
              </button>
              {!confirming && (
                <button
                  type="button"
                  onClick={() => {
                    setConfirming(true);
                  }}
                  className="btn"
                >
                  Disconnect
                </button>
              )}
            </div>
          )}
          {confirming && (
            <div
              role="group"
              aria-label="Confirm disconnect"
              className="border border-danger-subtle rounded p-3 stack-2"
            >
              <p>
                Disconnect GitLab? The stored token is deleted and collection stops. Collected
                inventory, evidence and findings are kept.
              </p>
              <div className="d-flex gap-2">
                <button type="button" onClick={() => void disconnect()} className="btn btn-primary">
                  Disconnect GitLab
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfirming(false);
                  }}
                  className="btn"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </>
      );
    }
  }

  return (
    <Card id="gitlab-heading" title="GitLab connection">
      <Saved message={saved} />
      {body}
    </Card>
  );
}

function OidcCard({ csrf, secretKey }: { csrf: string; secretKey: boolean | null }) {
  const { refresh } = useAuth();
  const [version, setVersion] = useState(0);
  const loaded = useLoad(`settings-oidc#${String(version)}`, (signal) => getOidcConfig(signal));
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);

  let body: ReactNode;
  if (loaded.error) {
    body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  } else if (loaded.loading || loaded.data === undefined) {
    body = <Loading what="the identity provider" />;
  } else {
    const config: OidcConfig | null = loaded.data;
    const deployment = config?.source === "deployment";
    if (editing && !deployment) {
      body = (
        <OidcForm
          csrf={csrf}
          config={config}
          secretKeyConfigured={secretKey}
          lockoutWarning
          onSaved={() => {
            setEditing(false);
            setSaved(
              "Identity provider saved. New sign-ins use it; current sessions keep their roles until they end.",
            );
            setVersion((value) => value + 1);
          }}
          onError={(error) => {
            if (error.status === 401) void refresh();
          }}
          onCancel={() => {
            setEditing(false);
          }}
        />
      );
    } else {
      body = (
        <>
          {deployment && <DeploymentNotice what="Sign-in" />}
          {config && (
            <Values
              rows={[
                ["Baluarte address", config.public_url],
                ["Redirect URI", config.redirect_uri],
                ["Issuer", config.issuer],
                ["Client ID", config.client_id],
                ["Client secret", secretLabel(config.client_secret)],
                ["Scopes", config.scopes],
                ["Roles claim", config.roles_claim],
                ["Admin groups", groupList(config.admin_groups)],
                ["Analyst groups", groupList(config.analyst_groups)],
                ["Auditor groups", groupList(config.auditor_groups)],
                ["Manager groups", groupList(config.manager_groups ?? [])],
                ["Finance groups", groupList(config.finance_groups ?? [])],
                ["MFA preset", PRESETS[config.preset ?? "generic"].label],
                [
                  "MFA proven by",
                  `amr: ${(config.mfa_amr ?? []).join(", ")}${
                    config.totp_fallback ? ", or built-in TOTP" : ""
                  }`,
                ],
              ]}
            />
          )}
          {!deployment && (
            <button
              type="button"
              onClick={() => {
                setSaved(null);
                setEditing(true);
              }}
              className="btn btn-primary"
            >
              <Icon icon={ACTION_ICONS.edit} size="md" inButton />
              Edit identity provider
            </button>
          )}
        </>
      );
    }
  }

  return (
    <Card id="oidc-heading" title="Identity provider">
      <Saved message={saved} />
      {body}
    </Card>
  );
}

function SystemCard({ info }: { info: SettingsInfo }) {
  const database = info.database;
  return (
    <Card id="system-heading" title="System">
      <Values
        rows={[
          ["Version", info.version],
          [
            "Database",
            database
              ? `${database.user ?? "?"}@${database.host ?? "?"}:${String(database.port ?? 5432)}/${database.name ?? "?"}${database.ssl_mode ? ` (sslmode ${database.ssl_mode})` : ""}`
              : "Not configured",
          ],
          ["Database password", database ? secretLabel(database.password) : "Not set"],
          [
            "Logging",
            info.logging
              ? `${info.logging.level}, ${info.logging.format}`
              : "Invalid; using INFO, json",
          ],
          [
            "Secret encryption key",
            info.secret_key === undefined ? "Unknown" : secretLabel(info.secret_key),
          ],
          [
            "Session lifetime",
            `${String(info.authentication.session_idle_minutes)} minutes idle, ${String(info.authentication.session_lifetime_minutes)} minutes at most`,
          ],
        ]}
      />
      <p className="small text-secondary">These come from the deployment and change only there.</p>
    </Card>
  );
}

export function SettingsPage() {
  const { session } = useAuth();
  const allowed =
    session.status === "signed_in" && session.user.permissions.includes("settings:manage");
  const phone = useDeviceClass() === "phone";

  return (
    <section aria-labelledby="page-title">
      <div>
        <PageHeader
          title="Settings"
          subtitle="Sign-in, connections, compliance, audit shipping, notifications and system details."
        />
      </div>
      {allowed && phone ? (
        <EmptyState title="Settings are changed on a larger screen." />
      ) : allowed ? (
        <SettingsContent csrf={session.user.csrf_token} />
      ) : (
        <p role="alert" className={errorClass}>
          Only administrators can view and change settings.
        </p>
      )}
    </section>
  );
}

/** Whether baseline changes need a second person (two-person review). */
function ReviewCard({ csrf }: { csrf: string }) {
  const { refresh } = useAuth();
  const [version, setVersion] = useState(0);
  const loaded = useLoad(`settings-governance#${String(version)}`, (signal) =>
    getGovernanceSettings(signal),
  );
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function change(required: boolean) {
    setSaving(true);
    setFailure(null);
    setMessage(null);
    try {
      await putGovernanceSettings({ require_review: required }, csrf);
      setMessage(
        required
          ? "Baseline changes now wait for a second person to approve them."
          : "Baseline changes now take effect without review.",
      );
      setVersion((value) => value + 1);
    } catch (error) {
      const apiError = asApiError(error);
      setFailure(apiError.message);
      if (apiError.status === 401) void refresh();
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card id="governance-title" title="Baseline change review">
      <p className="mt-1 text-secondary">
        When required, a new baseline version, or a change to where a baseline applies, takes effect
        only after someone other than the person who proposed it approves it under Governance →
        Changes. Every change is recorded either way, with whether it was reviewed. Turn this on
        once at least two people can manage baselines.
      </p>
      {loaded.error ? (
        <ErrorMessage error={loaded.error} retry={loaded.retry} />
      ) : loaded.data ? (
        <label className="mt-3 d-flex align-items-center gap-2 fw-medium">
          <input
            type="checkbox"
            checked={loaded.data.require_review}
            disabled={saving}
            onChange={(event) => void change(event.target.checked)}
            className="h-4 w-4"
          />
          Require a second person to approve baseline changes
        </label>
      ) : (
        <Loading what="the review setting" />
      )}
      {failure && (
        <p role="alert" className={errorClass}>
          {failure}
        </p>
      )}
      <Saved message={message} />
    </Card>
  );
}

/** Settings grouped by the job they serve, in the order a new deployment needs them. */
const GROUPS: readonly (readonly [string, string])[] = [
  ["settings-sign-in", "Sign-in and accounts"],
  ["settings-connections", "Connections and write access"],
  ["settings-governance", "Governance rules"],
  ["settings-people", "People and time"],
  ["settings-alerts", "Alerts and audit"],
  ["settings-system", "System details"],
];

function Group({ id, children }: { id: string; children: ReactNode }) {
  const title = GROUPS.find(([key]) => key === id)?.[1] ?? "";
  return (
    <section aria-labelledby={`${id}-title`} id={id} className="mb-4">
      <h2 id={`${id}-title`} className="h3 mb-2">
        {title}
      </h2>
      {children}
    </section>
  );
}

function SettingsContent({ csrf }: { csrf: string }) {
  const info = useLoad("settings", getSettings);
  const secretKey =
    info.data?.secret_key === undefined ? null : info.data.secret_key === "configured";

  return (
    <>
      <nav
        data-help="settings-groups"
        aria-label="Settings groups"
        className="d-flex flex-wrap gap-2 mb-3"
      >
        {GROUPS.map(([id, title]) => (
          <a key={id} href={`#${id}`} className="btn btn-sm">
            {title}
          </a>
        ))}
      </nav>
      <Group id="settings-sign-in">
        <OidcCard csrf={csrf} secretKey={secretKey} />
        <GitHubSignInCard
          csrf={csrf}
          secretKey={secretKey}
          publicUrl={info.data?.authentication.public_url}
        />
        <MfaEnrollmentsCard csrf={csrf} />
      </Group>
      <Group id="settings-connections">
        <GitLabCard csrf={csrf} secretKey={secretKey} />
        <LabelWriteTokenCard csrf={csrf} secretKey={secretKey} />
        <RemediationWriteTokenCard csrf={csrf} secretKey={secretKey} />
        <TemplateWriteTokenCard csrf={csrf} secretKey={secretKey} />
      </Group>
      <Group id="settings-governance">
        <ReviewCard csrf={csrf} />
        <ChangeEvidenceCard csrf={csrf} />
        <FindingDeadlinesCard csrf={csrf} />
        <ComplianceCard csrf={csrf} />
      </Group>
      <Group id="settings-people">
        <ManagerScopesCard csrf={csrf} />
        <TimeSettingsCard csrf={csrf} />
      </Group>
      <Group id="settings-alerts">
        <NotificationsCard csrf={csrf} />
        <AuditShippingCard csrf={csrf} />
      </Group>
      <Group id="settings-system">
        {info.error ? (
          <ErrorMessage error={info.error} retry={info.retry} />
        ) : info.data ? (
          <SystemCard info={info.data} />
        ) : (
          <Loading what="system information" />
        )}
        <CheckInCard csrf={csrf} />
      </Group>
    </>
  );
}
