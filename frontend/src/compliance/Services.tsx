import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router";

import type { BackupRun, Backups, RestoreRun, Service, ServiceConfigFile } from "../api/compliance";
import { saveDownload } from "../api/exports";
import { cardClass, CopyValue } from "../settings/parts";
import { formatTime } from "../time";
import { Markdown } from "./Markdown";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const cell = "px-3 py-2 align-top";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${String(bytes)} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

type Platform = "compose" | "helm";

const platforms: { id: Platform; label: string }[] = [
  { id: "compose", label: "Docker Compose" },
  { id: "helm", label: "Kubernetes (Helm)" },
];

function Badge({ tone, children }: { tone: "good" | "bad" | "neutral"; children: ReactNode }) {
  const tones = {
    good: "bg-success-subtle text-success-emphasis border border-success-subtle",
    bad: "bg-danger-subtle text-danger-emphasis border border-danger-subtle",
    neutral: "bg-secondary-subtle text-secondary-emphasis border border-secondary-subtle",
  };
  return (
    <span className={`d-inline-block rounded px-2 small fw-semibold text-nowrap ${tones[tone]}`}>
      {children}
    </span>
  );
}

/** "Running and healthy", "Running, not healthy" or "Not detected". */
export function serviceState(service: Service): {
  label: string;
  tone: "good" | "bad" | "neutral";
} {
  if (service.detected && service.healthy) return { label: "Running and healthy", tone: "good" };
  if (service.detected) return { label: "Running, not healthy", tone: "bad" };
  return { label: "Not detected", tone: service.required ? "bad" : "neutral" };
}

function download(file: ServiceConfigFile) {
  const blob = new Blob([file.content], { type: "text/plain;charset=utf-8" });
  saveDownload({ blob, filename: file.file_name, bytes: blob.size, exportId: null });
}

/** Docker Compose and Helm instructions as tabs, with the generated configuration to download. */
function HowTo({ service }: { service: Service }) {
  const [active, setActive] = useState<Platform>("compose");
  const id = useId();
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const next =
      (index + (event.key === "ArrowRight" ? 1 : -1) + platforms.length) % platforms.length;
    const platform = platforms[next];
    if (!platform) return;
    setActive(platform.id);
    tabs.current[next]?.focus();
  }

  const file = service.config?.[active];
  return (
    <div className="stack-3">
      <div role="tablist" aria-label={`How to run ${service.name}`} className="d-flex gap-1">
        {platforms.map((platform, index) => {
          const selected = platform.id === active;
          return (
            <button
              key={platform.id}
              ref={(element) => {
                tabs.current[index] = element;
              }}
              type="button"
              role="tab"
              id={`${id}-${platform.id}-tab`}
              aria-selected={selected}
              aria-controls={`${id}-${platform.id}-panel`}
              tabIndex={selected ? 0 : -1}
              onClick={() => {
                setActive(platform.id);
              }}
              onKeyDown={(event) => {
                onKeyDown(event, index);
              }}
              className={`nav-link ${selected ? "active" : ""}`}
            >
              {platform.label}
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id={`${id}-${active}-panel`}
        aria-labelledby={`${id}-${active}-tab`}
        className="stack-3"
      >
        <Markdown
          source={service.how_to[active]}
          label={`${service.name}, ${platforms.find((item) => item.id === active)?.label ?? ""}`}
        />
        {file && (
          <button
            type="button"
            onClick={() => {
              download(file);
            }}
            className="btn"
          >
            <Icon icon={ACTION_ICONS.download} size="md" inButton />
            Download {file.file_name}
          </button>
        )}
      </div>
    </div>
  );
}

function ServiceItem({ service }: { service: Service }) {
  const state = serviceState(service);
  return (
    <li className="border-bottom py-3 border-bottom-last-0 stack-2">
      <div className="d-flex flex-wrap align-items-baseline gap-2">
        <Badge tone={state.tone}>{state.label}</Badge>
        <h3 className="fw-medium">{service.name}</h3>
        <span className="small text-secondary">
          {service.required ? "Required by the profile" : "Optional"}
        </span>
      </div>
      <p className="text-secondary">{service.purpose}</p>
      {service.detail && <p className="text-secondary">{service.detail}</p>}
      {service.id === "audit-shipping" && (
        <p>
          Runs inside Baluarte; nothing to start.{" "}
          <Link to="/settings#audit-shipping">Configure audit log shipping in Settings</Link>
        </p>
      )}
      <details open={service.required && !(service.detected && service.healthy)}>
        <summary className="fw-medium text-primary">
          How to set it up
          <span className="visually-hidden">: {service.name}</span>
        </summary>
        <div className="mt-2">
          <HowTo service={service} />
        </div>
      </details>
    </li>
  );
}

/** Services Baluarte relies on but cannot start itself, with the steps to start them. */
export function ServicesSection({ services }: { services: Service[] }) {
  return (
    <section aria-labelledby="services-heading" className={cardClass}>
      <h2 id="services-heading" className="card-title">
        Services
      </h2>
      <p className="text-secondary">
        Some controls need a service running beside Baluarte. Baluarte cannot start containers
        itself, since that would need control of the host; it checks whether each service is working
        and shows how to start it.
      </p>
      {services.length === 0 ? (
        <p className="text-secondary">No services are needed.</p>
      ) : (
        <ul aria-label="Services" className="space-y-0">
          {services.map((service) => (
            <ServiceItem key={service.id} service={service} />
          ))}
        </ul>
      )}
    </section>
  );
}

function duration(run: BackupRun): string {
  const seconds = Math.max(
    0,
    Math.round((Date.parse(run.finished_at) - Date.parse(run.started_at)) / 1000),
  );
  if (Number.isNaN(seconds)) return "";
  if (seconds < 60) return `${String(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  return `${String(minutes)} min ${String(seconds % 60)} s`;
}

function Sha({ value }: { value: string }) {
  const [copied, setCopied] = useState<"yes" | "no" | null>(null);

  function copy() {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (!clipboard) {
      setCopied("no");
      return;
    }
    clipboard.writeText(value).then(
      () => {
        setCopied("yes");
      },
      () => {
        setCopied("no");
      },
    );
  }

  return (
    <span className="d-inline-flex flex-wrap align-items-center gap-2">
      <code title={value} className="font-monospace small">
        {value.slice(0, 12)}…
      </code>
      <button type="button" onClick={copy} aria-label={`Copy SHA-256 ${value}`} className="small">
        Copy
      </button>
      <span aria-live="polite" className="small text-secondary">
        {copied === "yes" ? "Copied." : copied === "no" ? "Copy failed." : ""}
      </span>
    </span>
  );
}

/** Recent database backups as reported by the backup service. */
export function BackupsPanel({ backups }: { backups: Backups }) {
  const last = backups.last_success;
  return (
    <section aria-labelledby="backups-heading" className={cardClass}>
      <h2 id="backups-heading" className="card-title">
        Backups
      </h2>
      <p className="text-secondary">
        {`Expected at least every ${String(backups.interval_hours)} hours. `}
        {last
          ? `Last successful backup: ${formatTime(last.finished_at)}${last.size_bytes === null ? "" : `, ${formatBytes(last.size_bytes)}`}${last.encrypted ? ", encrypted" : ""}${last.offsite_status === "copied" ? ", copied off site" : last.offsite_status === "failed" ? ", not copied off site" : ""}.`
          : "No successful backup has been reported."}
      </p>
      {last?.recipient && (
        <CopyValue label="Encrypted for (age recipient)" value={last.recipient} />
      )}
      {last?.offsite_location && <CopyValue label="Off-site copy" value={last.offsite_location} />}
      {backups.runs.length === 0 ? (
        <p className="text-secondary">The backup service has not reported any runs.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="table table-vcenter card-table mb-0">
            <caption className="visually-hidden">Recent backups</caption>
            <thead className="border-bottom small text-secondary text-uppercase">
              <tr>
                <th scope="col" className={cell}>
                  Started
                </th>
                <th scope="col" className={cell}>
                  Duration
                </th>
                <th scope="col" className={cell}>
                  Status
                </th>
                <th scope="col" className={cell}>
                  Size
                </th>
                <th scope="col" className={cell}>
                  SHA-256
                </th>
                <th scope="col" className={cell}>
                  Off site
                </th>
                <th scope="col" className={cell}>
                  Error
                </th>
              </tr>
            </thead>
            <tbody>
              {backups.runs.map((run) => (
                <tr key={run.id}>
                  <td className={`${cell} text-nowrap`}>{formatTime(run.started_at)}</td>
                  <td className={`${cell} text-nowrap`}>{duration(run)}</td>
                  <td className={cell}>
                    <Badge tone={run.status === "succeeded" ? "good" : "bad"}>
                      {run.status === "succeeded" ? "Succeeded" : "Failed"}
                    </Badge>
                  </td>
                  <td className={`${cell} text-nowrap`}>
                    {run.size_bytes === null ? "" : formatBytes(run.size_bytes)}
                  </td>
                  <td className={cell}>{run.sha256 && <Sha value={run.sha256} />}</td>
                  <td className={cell}>
                    {run.offsite_status === null ? (
                      <span className="text-secondary">Not configured</span>
                    ) : (
                      <Badge tone={run.offsite_status === "copied" ? "good" : "bad"}>
                        {run.offsite_status === "copied" ? "Copied" : "Failed"}
                      </Badge>
                    )}
                  </td>
                  <td className={`${cell} text-danger-emphasis`}>
                    {[run.error, run.offsite_error].filter(Boolean).join(" ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h3 className="h4 mt-4">Restore tests</h3>
      {backups.restores.length === 0 ? (
        <p className="text-secondary">
          No restore test has been reported. Run <code>baluarte-backup restore-test</code> with the
          private key mounted for that run (docs/OPERATIONS.md#restore-tests).
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="table table-vcenter card-table mb-0">
            <caption className="visually-hidden">Restore tests</caption>
            <thead className="border-bottom small text-secondary text-uppercase">
              <tr>
                <th scope="col" className={cell}>
                  Finished
                </th>
                <th scope="col" className={cell}>
                  Status
                </th>
                <th scope="col" className={cell}>
                  Backup
                </th>
                <th scope="col" className={cell}>
                  From
                </th>
                <th scope="col" className={cell}>
                  Checked
                </th>
                <th scope="col" className={cell}>
                  Error
                </th>
              </tr>
            </thead>
            <tbody>
              {backups.restores.map((run) => (
                <tr key={run.id}>
                  <td className={`${cell} text-nowrap`}>{formatTime(run.finished_at)}</td>
                  <td className={cell}>
                    <Badge tone={run.status === "succeeded" ? "good" : "bad"}>
                      {run.status === "succeeded" ? "Succeeded" : "Failed"}
                    </Badge>
                  </td>
                  <td className={cell}>{run.file_name ?? ""}</td>
                  <td className={cell}>
                    {run.source === "offsite" ? "Off site" : run.source === "local" ? "Local" : ""}
                  </td>
                  <td className={cell}>{restoreChecked(run)}</td>
                  <td className={`${cell} text-danger-emphasis`}>{run.error ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function restoreChecked(run: RestoreRun): string {
  if (run.schema_revision === null) return "";
  const parts = [`revision ${run.schema_revision}`];
  if (run.table_count !== null) parts.push(`${String(run.table_count)} tables`);
  if (run.audit_events !== null) {
    parts.push(
      run.digest_mismatches === 0
        ? `${String(run.audit_events)} audit events, digests match`
        : `${String(run.audit_events)} audit events, ${String(run.digest_mismatches ?? 0)} digests differ`,
    );
  }
  return parts.join(", ");
}
