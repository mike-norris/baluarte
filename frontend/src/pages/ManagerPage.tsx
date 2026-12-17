import { useId, useState, type FormEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";

import type { FrameworkId } from "../api/controls";
import { groupHref } from "../api/gitlab";
import {
  getOverview,
  getTrends,
  MAX_BUCKETS,
  percent,
  rowName,
  type Bucket,
  type ChangeWindow,
  type Focus,
  type OverviewRow,
  type TrendPoint,
  type Trends,
} from "../api/manager";
import { formatDuration, parseDate } from "../api/time";
import { useLoad } from "../api/useLoad";
import { useAsOf } from "../asof/context";
import { AsOfResult } from "../asof/AsOfResult";
import { ErrorMessage } from "../components/ErrorMessage";
import { linkClass } from "../components/styles";
import { frameworkLabels } from "../controls/format";
import {
  currentOnlyText,
  focusText,
  MANAGER,
  MANAGER_TIME,
  MANAGER_TRENDS,
  parentPath,
  readFocus,
  writeFocus,
} from "../manager/format";
import { LineChart } from "../manager/LineChart";
import { FocusPicker, ManagerTabs } from "../manager/parts";
import { PageHeader } from "../ui/PageHeader";
import { Sparkline } from "../ui/Sparkline";

function Header({ title, intro }: { title: string; intro: string }) {
  return (
    <div>
      <div>
        <PageHeader title={title} subtitle={<>{intro}</>} />
      </div>
      <ManagerTabs />
    </div>
  );
}

function changeText(window: ChangeWindow): string {
  if (window.total === 0) return "No changes";
  const parts = [
    `${percent(window.rate)} reviewed (${String(window.reviewed)} of ${String(window.total)})`,
  ];
  if (window.direct_pushes > 0) parts.push(`${String(window.direct_pushes)} direct pushes`);
  if (window.unknown > 0) parts.push(`${String(window.unknown)} unknown`);
  return parts.join(", ");
}

function Figure({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="d-contents">
      <dt className="fw-medium text-secondary">{term}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function RowCard({ row, focusTag }: { row: OverviewRow; focusTag: string | undefined }) {
  const [params] = useSearchParams();
  const name = rowName(row.key);
  const headingId = useId();
  // Projects without a value for the key cannot be filtered by tag; keep the focus instead.
  const tag =
    row.key.type === "tag" && row.key.value !== null ? `${row.key.key}:${row.key.value}` : focusTag;
  const group = row.key.type === "group" ? row.key.path : undefined;
  const findings = new URLSearchParams({ state: "open" });
  if (tag) findings.set("tag", tag);
  const overdue = new URLSearchParams({ overdue: "true" });
  if (tag) overdue.set("tag", tag);
  const frameworks = Object.entries(row.controls_not_met) as [FrameworkId, number][];
  const topLevel = group?.split("/")[0];
  const time = writeFocus(group ? { group } : tag ? { tag } : {});
  return (
    <article aria-labelledby={headingId} className="card card-body mb-3">
      <div className="d-flex flex-wrap align-items-baseline justify-content-between gap-2">
        <h2 id={headingId} className="fw-semibold">
          {row.key.type === "group" && !row.key.direct_only ? (
            <Link to={`${MANAGER}?${writeFocus({ group: row.key.path }, params).toString()}`}>
              {name}
            </Link>
          ) : (
            name
          )}
        </h2>
        {row.key.type === "group" && (
          <Link to={groupHref(row.key.gitlab_id)} className={` ${linkClass}`}>
            In the inventory
          </Link>
        )}
      </div>
      <dl className="d-grid column-gap-3 row-gap-2 cols-dl">
        <Figure term="Projects">
          {`${String(row.projects.monitored)} monitored`}
          {row.projects.excluded > 0 && `, ${String(row.projects.excluded)} excluded`}
        </Figure>
        <Figure term="Open findings">
          <Link to={`/findings?${findings.toString()}`}>
            {`${String(row.findings_open.total)} open`}
          </Link>
          {row.findings_open.total > 0 &&
            `: ${String(row.findings_open.critical)} critical, ${String(row.findings_open.high)} high, ${String(row.findings_open.medium)} medium, ${String(row.findings_open.low)} low`}
        </Figure>
        {row.findings_overdue !== undefined && row.findings_overdue !== null && (
          <Figure term="Overdue findings">
            {row.findings_overdue === 0 ? (
              "None"
            ) : (
              <Link to={`/findings?${overdue.toString()}`}>
                {`${String(row.findings_overdue)} past their deadline`}
              </Link>
            )}
          </Figure>
        )}
        <Figure term="Controls not met">
          {frameworks.length === 0 ? (
            "None"
          ) : (
            <Link to="/controls">
              {frameworks
                .map(
                  ([framework, count]) =>
                    `${frameworkLabels[framework] ?? framework}: ${String(count)}`,
                )
                .join("; ")}
            </Link>
          )}
        </Figure>
        <Figure term="Changes, last 30 days">
          <Link to="/merged-changes">{changeText(row.changes.days_30)}</Link>
        </Figure>
        <Figure term="Changes, last 90 days">{changeText(row.changes.days_90)}</Figure>
        <Figure term="Label drift">
          {row.label_drift === null ? (
            "No label taxonomy in force"
          ) : (
            <Link to={topLevel ? `/labels?group=${encodeURIComponent(topLevel)}` : "/labels"}>
              {`${String(row.label_drift)} items`}
            </Link>
          )}
        </Figure>
        <Figure term="Time, last 30 days">
          {row.time_30d === null ? (
            "Not collected yet"
          ) : (
            <Link to={`${MANAGER_TIME}?${time.toString()}`}>
              {`${formatDuration(row.time_30d.spent_seconds)} spent, ${row.time_30d.estimate_seconds === null ? "no estimate" : `${formatDuration(row.time_30d.estimate_seconds)} estimated`}`}
            </Link>
          )}
        </Figure>
      </dl>
    </article>
  );
}

/** The focus's recent trend in a strip of tiles, so the Trends tab is only for detail. */
export function trendTiles(
  points: readonly TrendPoint[],
): { label: string; latest: string; values: number[] }[] {
  const series = (pick: (point: TrendPoint) => number | null) =>
    points.map(pick).filter((value): value is number => value !== null);
  const open = series((point) => point.findings_open?.total ?? null);
  const pass = series((point) => point.rule_pass_rate);
  const review = series((point) => point.change_review_rate);
  return [
    { label: "Open findings", latest: open.length ? String(open.at(-1)) : "No data", values: open },
    { label: "Rules passing", latest: percent(pass.at(-1) ?? null), values: pass },
    { label: "Changes reviewed", latest: percent(review.at(-1) ?? null), values: review },
  ];
}

function TrendStrip({ focus }: { focus: Focus }) {
  const [params] = useSearchParams();
  const trends = useLoad(`trend-strip?${writeFocus(focus).toString()}`, (signal) =>
    getTrends(focus, "week", {}, signal),
  );
  if (!trends.data) return null;
  return (
    <section aria-label="Recent trend" className="mb-3">
      <div className="d-grid gap-3 cols-sm-3 mb-1">
        {trendTiles(trends.data.points).map((tile) => (
          <div key={tile.label} className="card card-body py-2">
            <div className="text-secondary small">{tile.label}</div>
            <div className="d-flex align-items-center justify-content-between gap-2">
              <span className="h3 mb-0 tabular-nums">{tile.latest}</span>
              <Sparkline values={tile.values} label={`${tile.label}, weekly`} />
            </div>
          </div>
        ))}
      </div>
      <Link to={`${MANAGER_TRENDS}?${writeFocus(focus, params).toString()}`} className="small tap">
        Weekly detail on Trends
      </Link>
    </section>
  );
}

/** Results rolled up by child group or tag value, each figure linking to its list. */
export function ManagerPage() {
  const [params] = useSearchParams();
  const focus = readFocus(params);
  const asOf = useAsOf();
  const key = `overview?${writeFocus(focus).toString()}@${asOf ?? "now"}`;
  const overview = useLoad(key, (signal) => getOverview(focus, signal, asOf));
  const parent = focus.group ? parentPath(focus.group) : null;
  const note = overview.data && asOf ? currentOnlyText(overview.data.current_only) : null;

  return (
    <section aria-labelledby="page-title">
      <Header
        title="Manager"
        intro="Posture, change review, labels and time across the groups and teams you follow."
      />
      <FocusPicker />
      {focus.group && (
        <p>
          <Link to={`${MANAGER}?${writeFocus(parent ? { group: parent } : {}, params).toString()}`}>
            {parent ? `Up to ${parent}` : "Back to all top-level groups"}
          </Link>
        </p>
      )}
      <AsOfResult answer={overview.data} />
      {note && <p className="text-secondary">{note}</p>}
      {!asOf && <TrendStrip focus={focus} />}
      {overview.error?.status === 404 && focus.group ? (
        <p role="alert" className="alert alert-danger text-body">
          {`There is no group ${focus.group} in the inventory. `}
          <Link to={MANAGER}>Back to all top-level groups</Link>
        </p>
      ) : overview.error ? (
        <ErrorMessage error={overview.error} retry={overview.retry} />
      ) : overview.data ? (
        overview.data.rows.length === 0 ? (
          <p className="text-secondary border border-dashed rounded p-3">
            {`Nothing to show for ${focusText(focus)}.`}
          </p>
        ) : (
          <div className="d-grid gap-3 cols-lg-2">
            {overview.data.rows.map((row) => (
              <RowCard key={rowName(row.key)} row={row} focusTag={focus.tag} />
            ))}
          </div>
        )
      ) : (
        <p role="status" className="text-secondary">
          Loading the overview…
        </p>
      )}
    </section>
  );
}

const dateFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
});

function bucketLabel(end: string): string {
  return dateFormat.format(new Date(end));
}

const count = (value: number) => String(Math.round(value));
const share = (value: number) => `${String(Math.round(value * 100))}%`;
const hours = (seconds: number) => `${String(Math.round(seconds / 360) / 10)}h`;

function TrendCharts({ trends }: { trends: Trends }) {
  const labels = trends.points.map((point) => bucketLabel(point.end));
  const at = <T,>(read: (point: Trends["points"][number]) => T) => trends.points.map(read);
  if (trends.points.length === 0) {
    return (
      <p className="text-secondary border border-dashed rounded p-3">No data in this period.</p>
    );
  }
  const note = currentOnlyText(trends.current_only);
  return (
    <div className="stack-3">
      <p className="text-secondary">
        {`${String(trends.projects)} projects. Open findings are left out of periods with no evaluation run.`}
        {note && ` ${note}`}
      </p>
      <div className="d-grid gap-3 cols-lg-2">
        <LineChart
          title="Open findings"
          labels={labels}
          format={count}
          series={[
            {
              name: "Critical",
              values: at((point) => point.findings_open?.critical ?? null),
            },
            { name: "High", values: at((point) => point.findings_open?.high ?? null) },
            { name: "Medium", values: at((point) => point.findings_open?.medium ?? null) },
            { name: "Low", values: at((point) => point.findings_open?.low ?? null) },
          ]}
        />
        <LineChart
          title="Rules passing"
          labels={labels}
          format={share}
          max={1}
          series={[
            {
              name: "Rules passing",
              values: at((point) => point.rule_pass_rate),
            },
          ]}
        />
        <LineChart
          title="Changes reviewed"
          labels={labels}
          format={share}
          max={1}
          series={[
            {
              name: "Changes reviewed",
              values: at((point) => point.change_review_rate),
            },
          ]}
        />
        <LineChart
          title="Time spent"
          labels={labels}
          format={hours}
          series={[
            {
              name: "Time spent",
              values: at((point) => point.time_spent_seconds),
            },
          ]}
        />
      </div>
    </div>
  );
}

function readBucket(value: string | null): Bucket {
  return value === "month" ? "month" : "week";
}

/** Open findings, rules passing, change review and time spent, week by week or month by month. */
export function TrendsPage() {
  const [params, setParams] = useSearchParams();
  const focus = readFocus(params);
  const bucket = readBucket(params.get("bucket"));
  const from = parseDate(params.get("from")) ?? undefined;
  const to = parseDate(params.get("to")) ?? undefined;
  const [problem, setProblem] = useState<string | null>(null);
  const key = `trends?${params.toString()}`;
  const trends = useLoad(key, (signal) => getTrends(focus, bucket, { from, to }, signal));

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => {
      const value = form.get(name);
      return typeof value === "string" ? value.trim() : "";
    };
    const nextFrom = parseDate(text("from"));
    const nextTo = parseDate(text("to"));
    if ((text("from") && !nextFrom) || (text("to") && !nextTo)) {
      setProblem("Enter dates as YYYY-MM-DD, or leave them empty for the default period.");
      return;
    }
    if (nextFrom && nextTo && nextFrom > nextTo) {
      setProblem("The start must be on or before the end.");
      return;
    }
    setProblem(null);
    const next = writeFocus(focus);
    const chosen = readBucket(text("bucket"));
    if (chosen === "month") next.set("bucket", "month");
    if (nextFrom) next.set("from", nextFrom);
    if (nextTo) next.set("to", nextTo);
    setParams(next);
  }

  return (
    <section aria-labelledby="page-title">
      <Header title="Trends" intro="How posture and change review moved over time." />
      <FocusPicker />
      <form
        key={params.toString()}
        onSubmit={apply}
        aria-label="Trend period"
        noValidate
        className="d-grid gap-3 rounded border p-3 cols-sm-4 align-items-sm-end"
      >
        <label className="fw-medium">
          Period
          <select name="bucket" defaultValue={bucket} className="form-select mt-1">
            <option value="week">Weekly</option>
            <option value="month">Monthly</option>
          </select>
        </label>
        <label className="fw-medium">
          From
          <input name="from" type="date" defaultValue={from ?? ""} className="form-control mt-1" />
        </label>
        <label className="fw-medium">
          To
          <input name="to" type="date" defaultValue={to ?? ""} className="form-control mt-1" />
        </label>
        <button type="submit" className="btn btn-primary">
          Show
        </button>
        <p className="small text-secondary span-sm-4">
          {`Empty dates show the last 12 periods. At most ${String(MAX_BUCKETS.week)} weeks or ${String(MAX_BUCKETS.month)} months.`}
        </p>
      </form>
      {problem && (
        <p role="alert" className="alert alert-danger text-body">
          {problem}
        </p>
      )}
      {trends.error?.status === 422 ? (
        <p role="alert" className="alert alert-danger text-body">
          {`That period is not possible: it must start before it ends and cover at most ${String(MAX_BUCKETS.week)} weeks or ${String(MAX_BUCKETS.month)} months.`}
        </p>
      ) : trends.error ? (
        <ErrorMessage error={trends.error} retry={trends.retry} />
      ) : trends.data ? (
        <TrendCharts trends={trends.data} />
      ) : (
        <p role="status" className="text-secondary">
          Loading trends…
        </p>
      )}
    </section>
  );
}
