import { useState } from "react";
import {
  dashboardItems,
  readDashboard,
  type Dashboard,
  type DashboardGrouping,
  type DashboardMetric,
  type DashboardName,
  type DashboardQuery,
} from "../api/dashboards";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { cardClass } from "../settings/parts";
import { band, bandLabels, type Band } from "../reports/bands";
import { Badge, type Tone } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

const NAMES: { key: DashboardName; label: string }[] = [
  { key: "delivery", label: "Delivery" },
  { key: "security", label: "Security and compliance" },
];

const GROUPINGS: { key: DashboardGrouping; label: string }[] = [
  { key: "", label: "Nothing (totals only)" },
  { key: "project", label: "Project" },
  { key: "team", label: "Team" },
  { key: "initiative", label: "Initiative" },
];

/** A figure as read: hours, percent, per week or a count; a dash when there is none. */
export function shown(unit: DashboardMetric["unit"], value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (unit === "percent") return `${value.toFixed(1)}%`;
  if (unit === "hours") return `${value.toFixed(1)} h`;
  if (unit === "per_week") return `${value.toFixed(2)} / week`;
  return String(value);
}

function isoDay(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function weeksAgo(weeks: number): string {
  const day = new Date();
  day.setUTCDate(day.getUTCDate() - weeks * 7);
  return isoDay(day);
}

interface Drill {
  group: string;
  groupLabel: string;
  metric: DashboardMetric;
  week: string | null;
}

function Items({
  name,
  query,
  drill,
  onClose,
}: {
  name: DashboardName;
  query: DashboardQuery;
  drill: Drill;
  onClose: () => void;
}) {
  const key = [name, query.since, query.until, query.groupBy, drill.group, drill.metric.key]
    .concat(drill.week ?? "")
    .join("|");
  const found = useLoad(`dashboard-items-${key}`, (signal) =>
    dashboardItems(name, query, drill.group, drill.metric.key, drill.week, signal),
  );
  return (
    <section aria-labelledby="dashboard-items-title" className={cardClass}>
      <div className="d-flex justify-content-between align-items-start gap-2">
        <h2 id="dashboard-items-title" className="card-title">
          {drill.metric.label}: {drill.groupLabel}
          {drill.week ? `, week of ${drill.week}` : ""}
        </h2>
        <button type="button" className="btn btn-sm" onClick={onClose}>
          Close
        </button>
      </div>
      <p className="text-secondary">{drill.metric.formula}</p>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading items…" rows={3} />
      ) : found.data.items.length === 0 ? (
        <p className="text-secondary">Nothing counts in this figure.</p>
      ) : (
        <>
          <div className="table-responsive">
            <table className="table table-sm">
              <thead>
                <tr>
                  <th>Counts as</th>
                  <th>Item</th>
                  <th>When</th>
                  <th>Note</th>
                </tr>
              </thead>
              <tbody>
                {found.data.items.map((item) => (
                  <tr key={`${item.figure}-${item.kind}-${String(item.id)}-${item.project}`}>
                    <td>{item.figure.replaceAll("_", " ")}</td>
                    <td>
                      {item.url ? <a href={item.url}>{item.label}</a> : item.label}
                      {item.severity && (
                        <>
                          {" "}
                          <Badge tone="secondary">{item.severity}</Badge>
                        </>
                      )}
                    </td>
                    <td>{item.at ? item.at.slice(0, 16).replace("T", " ") : ""}</td>
                    <td>{item.note ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {found.data.truncated && (
            <p className="text-secondary">Only the first 500 items are listed.</p>
          )}
        </>
      )}
    </section>
  );
}

const BAND_TONES: Record<Band, Tone> = {
  elite: "success",
  high: "info",
  medium: "warning",
  low: "danger",
};

function BandBadge({ metricKey, value }: { metricKey: string; value: number | null }) {
  const found = band(metricKey, value);
  if (!found) return null;
  return (
    <span className="ms-2 align-middle fs-5" title="DORA performance band">
      <Badge tone={BAND_TONES[found]}>{`${bandLabels[found]} (DORA)`}</Badge>
    </span>
  );
}

function Tiles({ dashboard, onDrill }: { dashboard: Dashboard; onDrill: (drill: Drill) => void }) {
  return (
    <ul className="list-unstyled row row-cards g-2" aria-label="Figures for the window">
      {dashboard.total.metrics.map((metric) => (
        <li key={metric.key} className="col-12 col-sm-6 col-lg-4">
          <div className={`${cardClass} h-100`}>
            <h2 className="h4 mb-1">{metric.label}</h2>
            {metric.available ? (
              <>
                <p className="h2 mb-1">
                  {shown(metric.unit, metric.value)}
                  <BandBadge metricKey={metric.key} value={metric.value} />
                </p>
                {metric.unit === "hours" && metric.detail.p85 !== undefined && (
                  <p className="text-secondary mb-1">
                    85th percentile {shown("hours", metric.detail.p85)}, from{" "}
                    {String(metric.detail.samples)}
                  </p>
                )}
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    onDrill({ group: "all", groupLabel: "All", metric, week: null });
                  }}
                >
                  List items
                </button>
              </>
            ) : (
              <p className="mb-1">
                <Badge tone="secondary">Unavailable</Badge> {metric.reason}
              </p>
            )}
            <p className="small text-secondary mt-2 mb-0">{metric.formula}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Periods one click away, each ending this week. */
const PRESETS = [
  { weeks: 4, label: "4 weeks" },
  { weeks: 12, label: "12 weeks" },
  { weeks: 26, label: "26 weeks" },
  { weeks: 52, label: "1 year" },
] as const;

export function DashboardsPage() {
  const [name, setName] = useState<DashboardName>("delivery");
  const [since, setSince] = useState(weeksAgo(11));
  const [until, setUntil] = useState(isoDay(new Date()));
  const [groupBy, setGroupBy] = useState<DashboardGrouping>("");
  const [drill, setDrill] = useState<Drill | null>(null);
  const query: DashboardQuery = { since, until, groupBy };
  const found = useLoad(`dashboard-${name}-${since}-${until}-${groupBy}`, (signal) =>
    readDashboard(name, query, signal),
  );
  const data = found.data;
  const today = isoDay(new Date());

  return (
    <div className="stack-3">
      <PageHeader
        title="Metrics"
        subtitle="Delivery and security over whole weeks, by project, team or initiative, never by person."
      />
      <div className="btn-group" role="group" aria-label="Metrics view">
        {NAMES.map((option) => (
          <button
            key={option.key}
            type="button"
            className={`btn ${option.key === name ? "btn-primary" : ""}`}
            aria-pressed={option.key === name}
            onClick={() => {
              setName(option.key);
              setDrill(null);
            }}
          >
            {option.label}
          </button>
        ))}
      </div>
      <form
        className={cardClass}
        onSubmit={(event) => {
          event.preventDefault();
        }}
      >
        <div className="d-flex flex-wrap align-items-end gap-2">
          <label className="fw-medium">
            From
            <input
              type="date"
              value={since}
              onChange={(event) => {
                setSince(event.currentTarget.value);
                setDrill(null);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            To
            <input
              type="date"
              value={until}
              onChange={(event) => {
                setUntil(event.currentTarget.value);
                setDrill(null);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Group by
            <select
              value={groupBy}
              onChange={(event) => {
                setGroupBy(event.currentTarget.value as DashboardGrouping);
                setDrill(null);
              }}
              className="form-select mt-1"
            >
              {GROUPINGS.map((option) => (
                <option key={option.key} value={option.key}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className="btn-group" role="group" aria-label="Period">
            {PRESETS.map((preset) => {
              const start = weeksAgo(preset.weeks - 1);
              const chosen = since === start && until === today;
              return (
                <button
                  key={preset.weeks}
                  type="button"
                  className={`btn ${chosen ? "btn-primary" : ""}`}
                  aria-pressed={chosen}
                  onClick={() => {
                    setSince(start);
                    setUntil(today);
                    setDrill(null);
                  }}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>
        </div>
      </form>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !data ? (
        <Loading label="Loading the dashboard…" />
      ) : (
        <>
          <p className="text-secondary">
            Weeks of {data.since} to {data.until} ({String(data.weeks.length)} weeks).
          </p>
          <Tiles dashboard={data} onDrill={setDrill} />
          {drill && (
            <Items
              name={name}
              query={query}
              drill={drill}
              onClose={() => {
                setDrill(null);
              }}
            />
          )}
          <section aria-labelledby="weekly-title" className={cardClass}>
            <h2 id="weekly-title" className="card-title">
              By week
            </h2>
            <div className="table-responsive">
              <table className="table table-sm">
                <thead>
                  <tr>
                    <th>Week of</th>
                    {data.total.metrics.map((m) => (
                      <th key={m.key} className="text-end">
                        {m.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.total.weeks.map((row) => (
                    <tr key={String(row.week)}>
                      <td>{String(row.week)}</td>
                      {data.total.metrics.map((m) => (
                        <td key={m.key} className="text-end">
                          {m.available ? (
                            <button
                              type="button"
                              className="btn btn-link p-0"
                              aria-label={`${m.label}, week of ${String(row.week)}`}
                              onClick={() => {
                                setDrill({
                                  group: "all",
                                  groupLabel: "All",
                                  metric: m,
                                  week: String(row.week),
                                });
                              }}
                            >
                              {shown(
                                m.unit === "per_week" ? "count" : m.unit,
                                row[m.key] as number | null,
                              )}
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {data.groups.length > 0 && (
            <section aria-labelledby="groups-title" className={cardClass}>
              <h2 id="groups-title" className="card-title">
                By {data.group_by}
              </h2>
              <p className="text-secondary">
                Listed by name. A project worked on by two teams counts in both.
              </p>
              <div className="table-responsive">
                <table className="table table-sm">
                  <thead>
                    <tr>
                      <th>{GROUPINGS.find((g) => g.key === data.group_by)?.label}</th>
                      {data.total.metrics.map((m) => (
                        <th key={m.key} className="text-end">
                          {m.label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.groups.map((group) => (
                      <tr key={group.key}>
                        <td>{group.label}</td>
                        {group.metrics.map((m) => (
                          <td key={m.key} className="text-end">
                            {m.available ? (
                              <button
                                type="button"
                                className="btn btn-link p-0"
                                aria-label={`${m.label}, ${group.label}`}
                                onClick={() => {
                                  setDrill({
                                    group: group.key,
                                    groupLabel: group.label,
                                    metric: m,
                                    week: null,
                                  });
                                }}
                              >
                                {shown(m.unit, m.value)}
                              </button>
                            ) : (
                              "—"
                            )}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
          {data.extra.evidence_gaps && (
            <section aria-labelledby="deployment-title" className={cardClass}>
              <h2 id="deployment-title" className="card-title">
                Rule coverage and evidence gaps
              </h2>
              {data.extra.rule_coverage && (
                <p>
                  {String(data.extra.rule_coverage.in_force)} of{" "}
                  {String(data.extra.rule_coverage.rule_types)} rule types are in force;{" "}
                  {String(data.extra.rule_coverage.controls_without_evidence)} controls have no
                  automated evidence.
                </p>
              )}
              <ul className="list-unstyled stack-1">
                {data.extra.evidence_gaps.map((gap) => (
                  <li key={gap.framework}>
                    <strong>
                      {gap.framework} {gap.version}
                    </strong>
                    : {String(gap.controls)} controls;{" "}
                    {Object.entries(gap.gaps)
                      .map(([kind, n]) => `${String(n)} ${kind.replaceAll("_", " ")}`)
                      .join(", ")}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <ul className="text-secondary">
            {data.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
