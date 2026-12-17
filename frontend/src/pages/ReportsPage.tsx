import { useState } from "react";

import { listUnits, unitLabel } from "../api/organization";
import {
  exportUrl,
  listBudgets,
  listReports,
  reportLines,
  runReport,
  setUnitBudget,
  type ReportCell,
  type ReportDefinition,
  type ReportKey,
  type ReportMeasure,
  type ReportQuery,
} from "../api/reporting";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

function amount(value: string | null, currency: string | null): string {
  if (value === null) return "Withheld";
  return `${Number(value).toFixed(2)}${currency ? ` ${currency}` : ""}`;
}

const KINDS: Record<string, string> = {
  department: "Department",
  cost_center: "Cost center",
  initiative: "Initiative",
};

/** Department, cost center and initiative budgets beside their actual; finance sets the first
 * two here (initiatives on Portfolio costs). */
function Budgets({ since, until }: { since: string; until: string }) {
  const { session } = useAuth();
  const signedIn = session.status === "signed_in" ? session.user : null;
  const canSet = signedIn?.permissions.includes("budgets:manage") ?? false;
  const csrf = signedIn?.csrf_token ?? "";
  const [version, setVersion] = useState(0);
  const found = useLoad(`report-budgets-${since}-${until}#${String(version)}`, (signal) =>
    listBudgets(since, until, signal),
  );
  const units = useLoad("report-units", (signal) => listUnits("active", signal));
  const [unitId, setUnitId] = useState("");
  const [from, setFrom] = useState(since.slice(0, 7));
  const [to, setTo] = useState(until.slice(0, 7));
  const [hours, setHours] = useState("");
  const [money, setMoney] = useState("");
  const [reason, setReason] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setProblems([]);
    try {
      await setUnitBudget(
        {
          org_unit_id: Number(unitId),
          start_month: `${from}-01`,
          end_month: `${to}-01`,
          hours: hours.trim() || null,
          amount: money.trim() || null,
          reason: reason.trim() || null,
        },
        csrf,
      );
      setMessage("The budget was set.");
      setReason("");
      setVersion((value) => value + 1);
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="budgets-title" className={cardClass}>
      <h2 id="budgets-title" className="card-title">
        Budget versus actual
      </h2>
      <p className="text-secondary">
        Each budget overlapping these months, beside the cost report&apos;s actual over the
        budget&apos;s whole period. Actual is withheld where the cost report withholds it.
      </p>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading budgets…" rows={2} />
      ) : found.data.lines.length === 0 ? (
        <p className="text-secondary">No budgets overlap these months.</p>
      ) : (
        <div className="table-responsive">
          <table className="table table-sm">
            <thead>
              <tr>
                <th>Budget for</th>
                <th>Period</th>
                <th className="text-end">Hours</th>
                <th className="text-end">Budget hours</th>
                <th className="text-end">Spent</th>
                <th className="text-end">Budget</th>
                <th className="text-end">Remaining</th>
              </tr>
            </thead>
            <tbody>
              {found.data.lines.map((line) => (
                <tr key={`${line.kind}-${String(line.budget_id)}`}>
                  <td>
                    {KINDS[line.kind] ?? line.kind}: {line.label}
                    {line.withheld && (
                      <>
                        {" "}
                        <Badge tone="secondary">Withheld</Badge>
                      </>
                    )}
                  </td>
                  <td>
                    {line.period}
                    {line.version > 1 ? ` (version ${String(line.version)})` : ""}
                  </td>
                  <td className="text-end">{Number(line.hours).toFixed(2)}</td>
                  <td className="text-end">
                    {line.budget_hours === null ? "—" : Number(line.budget_hours).toFixed(2)}
                  </td>
                  <td className="text-end">
                    {line.actual === null || line.provisional === null
                      ? "Withheld"
                      : amount(
                          String(Number(line.actual) + Number(line.provisional)),
                          line.currency,
                        )}
                  </td>
                  <td className="text-end">
                    {line.budget_amount === null ? "—" : amount(line.budget_amount, line.currency)}
                  </td>
                  <td className="text-end">
                    {line.budget_amount === null
                      ? line.remaining_hours === null
                        ? "—"
                        : `${Number(line.remaining_hours).toFixed(2)} h`
                      : amount(line.remaining_amount, line.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canSet && (
        <>
          <p role="status" className="text-success-emphasis">
            {message ?? ""}
          </p>
          <Problems messages={problems} />
          <form
            className="d-flex flex-wrap align-items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <label className="fw-medium">
              Department or cost center
              <select
                required
                value={unitId}
                onChange={(event) => {
                  setUnitId(event.currentTarget.value);
                }}
                className="form-select mt-1"
              >
                <option value="">Choose one</option>
                {(units.data?.items ?? []).map((unit) => (
                  <option key={unit.id} value={String(unit.id)}>
                    {KINDS[unit.kind]}: {unitLabel(unit)}
                  </option>
                ))}
              </select>
            </label>
            <label className="fw-medium">
              First month
              <input
                type="month"
                required
                value={from}
                onChange={(event) => {
                  setFrom(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Last month
              <input
                type="month"
                required
                value={to}
                onChange={(event) => {
                  setTo(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Budget hours
              <input
                inputMode="decimal"
                value={hours}
                onChange={(event) => {
                  setHours(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Budget amount
              <input
                inputMode="decimal"
                value={money}
                onChange={(event) => {
                  setMoney(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <label className="fw-medium">
              Reason for a change
              <input
                value={reason}
                maxLength={2000}
                onChange={(event) => {
                  setReason(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button
              type="submit"
              className="btn"
              disabled={busy || !unitId || (!hours.trim() && !money.trim())}
            >
              Set budget
            </button>
          </form>
        </>
      )}
    </section>
  );
}

function thisMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

const SOURCES: Record<string, string> = {
  closed: "closed, from its frozen lines",
  calculated: "open, calculated today (provisional)",
  timesheets: "from submitted and approved timesheets",
};

function figure(measure: ReportMeasure, value: string | null | undefined, currency: string | null) {
  if (value === null) return "Withheld";
  const number = Number(value ?? 0);
  if (measure.unit === "count") return String(Math.round(number));
  if (measure.unit === "money") return `${number.toFixed(2)}${currency ? ` ${currency}` : ""}`;
  return number.toFixed(2);
}

function Figures({
  cell,
  measures,
  currency,
}: {
  cell: ReportCell;
  measures: ReportMeasure[];
  currency: string | null;
}) {
  return (
    <>
      {measures.map((measure) => (
        <td key={measure.key} className="text-end">
          {figure(measure, cell.measures[measure.key], currency)}
        </td>
      ))}
    </>
  );
}

/** The lines behind one figure, as far as the reader may see them. */
function Lines({
  report,
  query,
  title,
  onClose,
}: {
  report: string;
  query: ReportQuery;
  title: string;
  onClose: () => void;
}) {
  const key = `report-lines-${report}-${JSON.stringify(query)}`;
  const found = useLoad(key, (signal) => reportLines(report, query, signal));
  return (
    <section aria-labelledby="report-lines-title" className={cardClass}>
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h2 id="report-lines-title" className="card-title mb-0">
          Lines behind {title}
        </h2>
        <button type="button" className="btn btn-sm ms-auto" onClick={onClose}>
          Close
        </button>
      </div>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading the lines…" />
      ) : (
        <>
          {found.data.truncated && (
            <p className="text-warning-emphasis">
              Only the first {found.data.lines.length} lines are listed. Narrow the report to see
              the rest.
            </p>
          )}
          <div className="table-responsive mt-2">
            <table className="table table-sm">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Person</th>
                  <th>Work</th>
                  <th className="text-end">Hours</th>
                  <th>How it counted</th>
                </tr>
              </thead>
              <tbody>
                {found.data.lines.map((line, index) => {
                  const detail = line.detail;
                  const work = [detail.project, detail.epic, detail.category, detail.initiative]
                    .filter((part) => typeof part === "string" && !part.startsWith("No "))
                    .join(" · ");
                  const how = line.money
                    ? `${String(line.money.hourly_amount ?? "no rate")} ${String(line.money.rate_currency ?? "")} × ${String(line.money.loaded_factor ?? "")} × ${String(line.money.exchange_rate ?? "")} = ${String(line.money.reporting_amount ?? "unpriced")}; CapEx ${String(line.money.capex_percent ?? 0)}%`
                    : typeof detail.state === "string"
                      ? detail.state
                      : typeof detail.approval === "string"
                        ? detail.approval
                        : "";
                  return (
                    <tr key={line.line_key ?? `line-${String(index)}`}>
                      <td>{line.work_date}</td>
                      <td>{line.person ?? <span className="text-secondary">Not shown</span>}</td>
                      <td>{work || String(detail.category ?? "")}</td>
                      <td className="text-end">{Number(line.hours).toFixed(2)}</td>
                      <td className="text-secondary">{how}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Definition({ definition }: { definition: ReportDefinition }) {
  return (
    <details className="mt-3">
      <summary className="fw-medium">How these figures are calculated</summary>
      <dl className="mt-2">
        {definition.measures.map((measure) => (
          <div key={measure.key}>
            <dt>{measure.label}</dt>
            <dd className="text-secondary">{measure.formula}</dd>
          </div>
        ))}
      </dl>
      <h3 className="h4">Sources</h3>
      <ul>
        {definition.sources.map((source) => (
          <li key={source}>{source}</li>
        ))}
      </ul>
      <h3 className="h4">Limitations</h3>
      <ul>
        {definition.limitations.map((limit) => (
          <li key={limit}>{limit}</li>
        ))}
      </ul>
    </details>
  );
}

function Result({
  definition,
  query,
  onDrill,
}: {
  definition: ReportDefinition;
  query: ReportQuery;
  onDrill: (keys: ReportKey[]) => void;
}) {
  const key = `report-${definition.key}-${JSON.stringify(query)}`;
  const found = useLoad(key, (signal) => runReport(definition.key, query, signal));
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Running the report…" />;
  const result = found.data;
  const labels = new Map(definition.dimensions.map((d) => [d.key, d.label]));
  const measures = result.definition.measures;
  return (
    <section aria-labelledby="report-result-title" className={cardClass}>
      <h2 id="report-result-title" className="card-title">
        {result.definition.title}, {result.since.slice(0, 7)} to {result.until.slice(0, 7)}
      </h2>
      <div className="d-flex flex-wrap gap-2 mb-2">
        <a className="btn btn-sm" href={exportUrl(definition.key, query, "csv")} download>
          Export CSV
        </a>
        <a className="btn btn-sm" href={exportUrl(definition.key, query, "xlsx")} download>
          Export .xlsx
        </a>
      </div>
      <ul className="list-unstyled stack-1 text-secondary">
        {result.coverage.map((month) => (
          <li key={month.month}>
            {month.month.slice(0, 7)}: {SOURCES[month.source] ?? month.source}, {month.lines} lines
            {month.submitted > 0
              ? `, ${String(month.submitted)} timesheets waiting for approval`
              : ""}
            {month.unpriced_lines > 0 ? `, ${String(month.unpriced_lines)} unpriced` : ""}
          </li>
        ))}
      </ul>
      <div className="table-responsive">
        <table className="table table-sm">
          <thead>
            <tr>
              {result.group_by.map((dimension) => (
                <th key={dimension}>{labels.get(dimension) ?? dimension}</th>
              ))}
              {measures.map((measure) => (
                <th key={measure.key} className="text-end">
                  {measure.label}
                </th>
              ))}
              <th>
                <span className="visually-hidden">Lines</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {result.groups.map((group) => {
              const name = group.keys.map((k) => k.label).join(" / ");
              return (
                <tr key={group.keys.map((k) => `${k.dimension}=${k.key}`).join("&")}>
                  {group.keys.map((k) => (
                    <td key={k.dimension}>
                      {k.label}
                      {group.figures.withheld && k === group.keys[group.keys.length - 1] && (
                        <>
                          {" "}
                          <Badge tone="secondary">Withheld</Badge>
                        </>
                      )}
                    </td>
                  ))}
                  <Figures cell={group.figures} measures={measures} currency={result.currency} />
                  <td>
                    <button
                      type="button"
                      className="btn btn-sm"
                      aria-label={`Lines behind ${name}`}
                      onClick={() => {
                        onDrill(group.keys);
                      }}
                    >
                      Lines
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="fw-medium">
              {result.group_by.length > 0 ? <td colSpan={result.group_by.length}>Total</td> : <></>}
              <Figures cell={result.total} measures={measures} currency={result.currency} />
              <td>
                <button
                  type="button"
                  className="btn btn-sm"
                  aria-label="Lines behind the total"
                  onClick={() => {
                    onDrill([]);
                  }}
                >
                  Lines
                </button>
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
      <Definition definition={result.definition} />
    </section>
  );
}

type Period = "month" | "quarter" | "year";

/** Questions people ask most, each a report, its groupings and a period ending this month. */
const TEMPLATES: { title: string; report: string; groupBy: string[]; period: Period }[] = [
  {
    title: "Hours by initiative this quarter",
    report: "hours",
    groupBy: ["initiative"],
    period: "quarter",
  },
  {
    title: "Hours by category this month",
    report: "hours",
    groupBy: ["category"],
    period: "month",
  },
  { title: "Labor cost by team this month", report: "cost", groupBy: ["team"], period: "month" },
  {
    title: "CapEx and OpEx by project this year",
    report: "cost",
    groupBy: ["classification", "project"],
    period: "year",
  },
  {
    title: "Capitalized by project this quarter",
    report: "capitalization",
    groupBy: ["project"],
    period: "quarter",
  },
];

/** The first month of the calendar quarter or year containing this month, or this month. */
export function periodStart(period: Period, today = new Date()): string {
  const year = today.getUTCFullYear();
  const month = today.getUTCMonth();
  let first = month;
  if (period === "quarter") first = month - (month % 3);
  if (period === "year") first = 0;
  return `${String(year)}-${String(first + 1).padStart(2, "0")}`;
}

function Templates({
  reports,
  onChoose,
}: {
  reports: readonly ReportDefinition[];
  onChoose: (template: (typeof TEMPLATES)[number]) => void;
}) {
  const usable = TEMPLATES.filter((template) => {
    const report = reports.find((r) => r.key === template.report);
    return report && template.groupBy.every((key) => report.dimensions.some((d) => d.key === key));
  });
  if (usable.length === 0) return null;
  return (
    <nav aria-label="Report templates" className="d-flex flex-wrap align-items-center gap-2">
      <span className="text-secondary">Start from a template:</span>
      {usable.map((template) => (
        <button
          key={template.title}
          type="button"
          className="btn btn-sm"
          onClick={() => {
            onChoose(template);
          }}
        >
          {template.title}
        </button>
      ))}
    </nav>
  );
}

/** Hours and cost by any dimension; every figure drills down to its lines. */
export function ReportsPage() {
  const reports = useLoad("reports", (signal) => listReports(signal));
  const [chosen, setChosen] = useState("");
  const [since, setSince] = useState(thisMonth());
  const [until, setUntil] = useState(thisMonth());
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const [drill, setDrill] = useState<ReportKey[] | null>(null);

  const available = reports.data ?? [];
  const definition = available.find((r) => r.key === chosen) ?? available[0];
  const groupBy = [first, second].filter(Boolean);
  const query: ReportQuery = { since: `${since}-01`, until: `${until}-01`, groupBy };

  return (
    <div className="stack-3">
      <PageHeader
        title="Reports"
        subtitle="Hours, cost and capitalization by any dimension, with budgets."
      />
      {reports.error ? (
        <ErrorMessage error={reports.error} retry={reports.retry} />
      ) : !reports.data ? (
        <Loading label="Loading reports…" />
      ) : !definition ? (
        <p className="text-secondary">No reports are available to you.</p>
      ) : (
        <>
          <Templates
            reports={available}
            onChoose={(template) => {
              setChosen(template.report);
              setFirst(template.groupBy[0] ?? "");
              setSecond(template.groupBy[1] ?? "");
              setSince(periodStart(template.period));
              setUntil(thisMonth());
              setDrill(null);
            }}
          />
          <form
            className={cardClass}
            onSubmit={(event) => {
              event.preventDefault();
            }}
          >
            <div className="d-flex flex-wrap align-items-end gap-2">
              <label className="fw-medium">
                Report
                <select
                  value={definition.key}
                  onChange={(event) => {
                    setChosen(event.currentTarget.value);
                    setFirst("");
                    setSecond("");
                    setDrill(null);
                  }}
                  className="form-select mt-1"
                >
                  {available.map((r) => (
                    <option key={r.key} value={r.key}>
                      {r.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="fw-medium">
                From
                <input
                  type="month"
                  required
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
                  type="month"
                  required
                  value={until}
                  onChange={(event) => {
                    setUntil(event.currentTarget.value);
                    setDrill(null);
                  }}
                  className="form-control mt-1"
                />
              </label>
              {[
                { label: "Group by", value: first, set: setFirst },
                { label: "Then by", value: second, set: setSecond },
              ].map((control) => (
                <label key={control.label} className="fw-medium">
                  {control.label}
                  <select
                    value={control.value}
                    onChange={(event) => {
                      control.set(event.currentTarget.value);
                      setDrill(null);
                    }}
                    className="form-select mt-1"
                  >
                    <option value="">Nothing</option>
                    {definition.dimensions.map((d) => (
                      <option key={d.key} value={d.key} title={d.description}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
          </form>
          {definition.presets.length > 0 && (
            <div className="d-flex flex-wrap align-items-center gap-2">
              <span className="text-secondary">Start from:</span>
              {definition.presets.map((preset) => (
                <button
                  key={preset.key}
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setFirst(preset.group_by[0] ?? "");
                    setSecond(preset.group_by[1] ?? "");
                    setDrill(null);
                  }}
                >
                  {preset.title}
                </button>
              ))}
            </div>
          )}
          {since && until && (
            <Result
              definition={definition}
              query={query}
              onDrill={(keys) => {
                setDrill(keys);
              }}
            />
          )}
          {drill && (
            <Lines
              report={definition.key}
              query={{
                since: query.since,
                until: query.until,
                filters: Object.fromEntries(drill.map((k) => [k.dimension, k.key])),
              }}
              title={drill.length ? drill.map((k) => k.label).join(" / ") : "the total"}
              onClose={() => {
                setDrill(null);
              }}
            />
          )}
          {definition.key !== "hours" && since && until && (
            <Budgets since={query.since} until={query.until} />
          )}
        </>
      )}
    </div>
  );
}
