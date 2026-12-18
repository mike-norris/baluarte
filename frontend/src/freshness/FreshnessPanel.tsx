import type { CollectionKind, FreshnessReport } from "../api/gitlab";
import { formatTime } from "../time";
import { DataAge } from "../ui/DataAge";
import { freshnessLabels, needsAttention } from "./status";

const kinds: { kind: CollectionKind; label: string }[] = [
  { kind: "projects", label: "Projects" },
  { kind: "groups", label: "Groups" },
  { kind: "capabilities", label: "Capabilities" },
];

function headline(report: FreshnessReport): string {
  const hours = Math.round(report.stale_after_minutes / 60);
  switch (report.status) {
    case "failed":
      return "The latest collection could not finish. The inventory shows the last values read.";
    case "never":
      return "No collection has completed yet, so the inventory may be empty or incomplete.";
    case "stale":
      return `The last successful collection was more than ${String(hours)} hours ago. The inventory shows the last values read.`;
    case "partial":
      return "The latest collection finished, but some resources could not be confirmed.";
    case "fresh":
      return "Inventory is up to date.";
    case "not_configured":
      return "GitLab is not configured.";
  }
}

export function FreshnessPanel({ report }: { report: FreshnessReport }) {
  if (report.status === "not_configured") {
    return (
      <section aria-labelledby="freshness-title" className="rounded border p-3">
        <h2 id="freshness-title" className="alert-title h4">
          GitLab is not configured
        </h2>
        <p className="mt-1 text-secondary">
          An administrator needs to set the GitLab URL and a read-only token before the inventory
          can be collected.
        </p>
      </section>
    );
  }
  const urgent = needsAttention(report.status);
  const oldestSuccess = Object.values(report.collections)
    .map((entry) => entry.last_success_at)
    .filter((at): at is string => at !== null)
    .sort()[0];
  return (
    <DataAge
      id="freshness-title"
      title={`Collection status: ${freshnessLabels[report.status]}`}
      status={report.status}
      verb="collected"
      at={oldestSuccess ?? null}
    >
      <p className="mb-0" role={urgent ? "alert" : undefined}>
        {headline(report)}
      </p>
      <dl className="row g-2 mt-2 mb-0">
        {kinds.map(({ kind, label }) => {
          const entry = report.collections[kind];
          if (!entry) return null;
          const lastRun = entry.last_run;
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
                {lastRun?.error &&
                  (lastRun.status === "failed" || lastRun.status === "partial") && (
                    <dd className="mt-1 text-break">
                      Last run {lastRun.status === "failed" ? "failed" : "was partial"}:{" "}
                      {lastRun.error}
                    </dd>
                  )}
              </div>
            </div>
          );
        })}
      </dl>
    </DataAge>
  );
}
