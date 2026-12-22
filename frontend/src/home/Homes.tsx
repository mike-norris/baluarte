import { IconCircleCheck, IconCircleDashed, IconExternalLink } from "@tabler/icons-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { channelLabels, getChangeRequests, getSaved } from "../api/changeRequests";
import { connectionName, listConnections } from "../api/connections";
import { getBackups, getProfile } from "../api/compliance";
import { getReviewStandings, type ReviewStanding } from "../api/controlReviews";
import { frameworkIds } from "../api/controls";
import { listFindings } from "../api/evaluations";
import { getEvidenceGaps } from "../api/evidenceGaps";
import { getPeriods } from "../api/periods";
import { listOwnControls, ownControlPath } from "../api/ownControls";
import { listPeople } from "../api/people";
import { listAssignments } from "../api/policies";
import {
  duration,
  getMissingTime,
  getTimer,
  getTimesheet,
  getTimesheetQueue,
  stateLabels as timesheetStateLabels,
  type PeriodStatus,
} from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { frameworkLabel, statusLabels as controlStatusLabels } from "../controls/format";
import { severityLabels } from "../findings/format";
import { ruleLabel } from "../findings/RuleName";
import { freshnessColor, freshnessLabels } from "../freshness/status";
import { lastQuarter } from "../pages/EvidenceGapsPage";
import { plural } from "../plural";
import { formatAge } from "../time";
import { Icon } from "../ui/Icon";
import { KpiCard } from "../ui/KpiCard";
import { Loading } from "../ui/Loading";
import { WaitingCard } from "../waiting/WaitingCard";
import { Rhythm } from "./Habits";
import { rankFindings, rankRequests, weekStart } from "./views";

/** A card with a heading, its content and one next step. */
function HomeCard({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card mb-3" aria-label={title}>
      <div className="card-header">
        <h2 className="card-title">{title}</h2>
        {action && <div className="card-actions">{action}</div>}
      </div>
      <div className="card-body">{children}</div>
    </section>
  );
}

function Tiles({ children }: { children: ReactNode }) {
  return <div className="row row-cards mb-3">{children}</div>;
}

function Tile(props: Parameters<typeof KpiCard>[0]) {
  return (
    <div className="col-sm-6 col-lg-3">
      <KpiCard {...props} />
    </div>
  );
}

const unknown = "—";

/** How many items a page holds, with "+" when more pages follow. */
function pageCount(page: { items: readonly unknown[]; next_after_id: number | null }): string {
  return `${String(page.items.length)}${page.next_after_id === null ? "" : "+"}`;
}

function weekSummary(minutes: number, expectedMinutes: number): string {
  if (minutes === 0) return "Nothing logged yet this week.";
  if (expectedMinutes > 0) {
    return `${duration(minutes)} logged of ${duration(expectedMinutes)} expected.`;
  }
  return `${duration(minutes)} logged.`;
}

/** Developer: is my time in? */
export function MyWeek() {
  const monday = weekStart(new Date());
  const sheet = useLoad(`home:sheet:${monday}`, (signal) => getTimesheet(monday, null, signal));
  const timer = useLoad("home:timer", (signal) => getTimer(signal));
  const data = sheet.data;
  const percent =
    data && data.expected_minutes > 0
      ? Math.min(100, Math.round((data.minutes / data.expected_minutes) * 100))
      : null;
  const state = data?.current?.state ?? null;
  return (
    <>
      <Rhythm done={data ? state === "submitted" || state === "approved" : undefined}>
        Submit your week by Friday
      </Rhythm>
      <HomeCard
        title={`Week of ${monday}`}
        action={
          <Link to="/my-time" className="btn btn-primary">
            {data?.can_submit ? "Submit week" : "Log time"}
          </Link>
        }
      >
        {sheet.loading && <Loading />}
        {sheet.error && <p className="text-secondary mb-0">Your timesheet could not be read.</p>}
        {data && (
          <>
            <p className="mb-2">
              {weekSummary(data.minutes, data.expected_minutes)}
              {state && ` ${timesheetStateLabels[state]}.`}
            </p>
            {percent !== null && (
              <div
                className="progress progress-sm"
                role="progressbar"
                aria-label="Time logged this week"
                aria-valuenow={percent}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div className="progress-bar" style={{ width: `${String(percent)}%` }} />
              </div>
            )}
          </>
        )}
        {timer.data?.timer && (
          <p className="mt-3 mb-0">
            {`Timer running since ${formatAge(timer.data.timer.started_at)} on ${timer.data.timer.target?.reference ?? timer.data.timer.category}. `}
            <Link to="/my-time">Stop it</Link>
          </p>
        )}
      </HomeCard>
      <WaitingCard />
    </>
  );
}

/** Each person once, with the start of each of their periods, oldest first. */
function weeksByPerson(periods: readonly PeriodStatus[]): { person: string; weeks: string[] }[] {
  const byPerson = new Map<string, string[]>();
  for (const period of periods) {
    byPerson.set(period.person, [...(byPerson.get(period.person) ?? []), period.period_start]);
  }
  return [...byPerson].map(([person, weeks]) => ({ person, weeks: weeks.sort() }));
}

/** Engineering manager: is my team on track? */
export function TeamPulse() {
  const queue = useLoad("home:queue", (signal) => getTimesheetQueue(signal));
  const missing = useLoad("home:missing", (signal) => getMissingTime(signal));
  const periods = missing.data?.periods ?? [];
  const late = weeksByPerson(periods.filter((period) => period.missing));
  const short = weeksByPerson(
    periods.filter((period) => !period.missing && period.short_minutes > 0),
  );
  return (
    <>
      <Rhythm done={queue.data ? queue.data.length === 0 : undefined}>
        Approve last week's timesheets by Monday
      </Rhythm>
      <Tiles>
        <Tile
          label="Timesheets to approve"
          value={queue.data ? queue.data.length : unknown}
          href="/timesheets"
        />
        <Tile
          label="People not submitted"
          value={missing.data ? late.length : unknown}
          footnote="Past the grace period"
          href="/timesheets"
        />
        <Tile
          label="People short of schedule"
          value={missing.data ? short.length : unknown}
          href="/timesheets"
        />
      </Tiles>
      <HomeCard
        title="Who has not submitted"
        action={
          <Link to="/manager" className="btn">
            Team trends
          </Link>
        }
      >
        {missing.loading && <Loading />}
        {missing.data && late.length === 0 && (
          <p className="text-secondary mb-0">Everyone has submitted. Nice.</p>
        )}
        {late.length > 0 && (
          <ul className="list-unstyled mb-0">
            {late.slice(0, 8).map(({ person, weeks }) => (
              <li key={person}>
                {`${person}: ${String(weeks.length)} ${weeks.length === 1 ? "period" : "periods"}, the oldest from ${weeks[0] ?? ""}`}
              </li>
            ))}
          </ul>
        )}
      </HomeCard>
    </>
  );
}

function deadline(finding: { overdue?: boolean; due_on?: string | null }): string {
  if (finding.overdue) return " · overdue";
  if (finding.due_on) return ` · due ${finding.due_on}`;
  return "";
}

/** Security analyst: what do I fix next? */
export function FixQueue() {
  const open = useLoad("home:findings", (signal) => listFindings({ state: "open" }, null, signal));
  const mine = useLoad("home:findings:mine", (signal) =>
    listFindings({ state: "open", owner: "me" }, null, signal),
  );
  const items = open.data?.items ?? [];
  const ranked = rankFindings(items);
  const unowned = useLoad("home:findings:unowned", (signal) =>
    listFindings({ state: "open", owner: "none" }, null, signal),
  );
  return (
    <>
      <Rhythm done={unowned.data ? unowned.data.items.length === 0 : undefined}>
        Give every open finding an owner
      </Rhythm>
      <Tiles>
        <Tile
          label="Open findings"
          value={open.data ? pageCount(open.data) : unknown}
          href="/findings?state=open"
        />
        <Tile
          label="Overdue"
          value={open.data ? items.filter((f) => f.overdue).length : unknown}
          href="/findings?state=open&overdue=true"
        />
        <Tile
          label="Critical and high"
          value={
            open.data
              ? items.filter((f) => f.severity === "critical" || f.severity === "high").length
              : unknown
          }
          href="/findings?state=open"
        />
        <Tile
          label="Mine"
          value={mine.data ? pageCount(mine.data) : unknown}
          footnote="Open findings you own"
          href="/findings?state=open&owner=me"
        />
      </Tiles>
      <HomeCard
        title="Fix these next"
        action={
          <Link to="/findings?state=open" className="btn">
            All open findings
          </Link>
        }
      >
        {open.loading && <Loading />}
        {open.data && ranked.length === 0 && (
          <p className="text-secondary mb-0">Nothing is open. Nice.</p>
        )}
        {ranked.length > 0 && (
          <ol className="mb-0 ps-3">
            {ranked.slice(0, 5).map((finding) => (
              <li key={finding.id} className="mb-1">
                <Link to={`/findings/${String(finding.id)}`}>
                  {`${ruleLabel(finding.latest_evaluation?.rule_type, finding.rule_id)} on ${finding.project.path}`}
                </Link>
                <span className="text-secondary">
                  {` · ${severityLabels[finding.severity] ?? finding.severity}`}
                  {deadline(finding)}
                </span>
              </li>
            ))}
          </ol>
        )}
      </HomeCard>
    </>
  );
}

const MET_STATUSES = new Set(["met", "manual"]);

/** Controls whose reviews need the officer, most urgent first, with what each needs. */
export function reviewAttention(rows: readonly ReviewStanding[]) {
  const needs: { row: ReviewStanding; need: string; rank: number }[] = [];
  for (const row of rows) {
    if (row.problem) {
      needs.push({ row, need: "owner reports a problem", rank: 0 });
    } else if (row.overdue.length > 0) {
      const missed = row.overdue.length === 1 ? "review" : "reviews";
      needs.push({ row, need: `${String(row.overdue.length)} ${missed} missed`, rank: 1 });
    } else if (row.reviewed && !row.accountable) {
      needs.push({ row, need: "no one to ask", rank: 2 });
    } else if (row.due) {
      needs.push({ row, need: `due by ${row.due.end}`, rank: 3 });
    }
  }
  return needs.sort((a, b) => a.rank - b.rank);
}

/** Compliance officer: are our controls met, and what do I ask for next? */
export function Compliance() {
  const controls = useLoad("home:own-controls", (signal) => listOwnControls(signal));
  const requests = useLoad("home:change-requests", (signal) => getChangeRequests(signal));
  const done = useLoad("home:requests-done", (signal) => getSaved("done", signal));
  const reviewing = useLoad("home:control-reviews", (signal) => getReviewStandings(signal));
  const reviewNeeds = reviewAttention(reviewing.data?.controls ?? []);
  const all = (controls.data?.controls ?? []).filter((c) => c.status !== "not_applicable");
  const met = all.filter((c) => MET_STATUSES.has(c.status));
  const notMet = all.filter((c) => !MET_STATUSES.has(c.status));
  const asks = (requests.data?.items ?? []).filter((r) => r.kind !== "not_a_problem");
  const toAsk = rankRequests(asks.filter((r) => !r.saved || r.saved.state === "open"));
  const sent = asks.filter((r) => r.saved?.state === "sent");
  const recentlyDone = [...(done.data?.items ?? [])]
    .sort((a, b) => (b.done_at ?? "").localeCompare(a.done_at ?? ""))
    .slice(0, 3);
  return (
    <>
      <Rhythm done={requests.data ? toAsk.length === 0 : undefined}>
        Ask for every change that clears an open finding
      </Rhythm>
      <Tiles>
        <Tile
          label="Our controls met"
          value={controls.data ? `${String(met.length)} of ${String(all.length)}` : unknown}
          href="/own-controls"
        />
        <Tile
          label="Controls not met"
          value={controls.data ? notMet.length : unknown}
          footnote="Failing, not decided or not covered"
          href="/own-controls"
        />
        <Tile
          label="Changes to ask for"
          value={requests.data ? toAsk.length : unknown}
          footnote="Not sent to anyone yet"
          href="/changes-to-request"
        />
        <Tile
          label="Waiting on others"
          value={requests.data ? sent.length : unknown}
          footnote="Sent, not done yet"
          href="/changes-to-request"
        />
      </Tiles>
      <HomeCard
        title="Controls not met"
        action={
          <Link to="/own-controls" className="btn">
            All our controls
          </Link>
        }
      >
        {controls.loading && <Loading />}
        {controls.error && <p className="text-secondary mb-0">Your controls could not be read.</p>}
        {controls.data && all.length === 0 && (
          <p className="mb-0">
            You have no controls of your own yet.{" "}
            <Link to="/own-controls">Add one or import a spreadsheet</Link>
          </p>
        )}
        {controls.data && all.length > 0 && notMet.length === 0 && (
          <p className="text-secondary mb-0">Every control is met. Nice.</p>
        )}
        {notMet.length > 0 && (
          <ul className="list-unstyled mb-0">
            {notMet.slice(0, 6).map((control) => (
              <li key={control.id} className="mb-1">
                <Link to={ownControlPath(control.id)}>
                  {`${control.key} ${control.version.name}`}
                </Link>
                <span className="text-secondary">{` · ${controlStatusLabels[control.status]}`}</span>
              </li>
            ))}
          </ul>
        )}
      </HomeCard>
      <HomeCard
        title="Control reviews"
        action={
          <Link to="/control-reviews" className="btn">
            All control reviews
          </Link>
        }
      >
        {reviewing.loading && <Loading />}
        {reviewing.error && (
          <p className="text-secondary mb-0">Control reviews could not be read.</p>
        )}
        {reviewing.data && reviewNeeds.length === 0 && (
          <p className="text-secondary mb-0">No review is missed and no owner reports a problem.</p>
        )}
        {reviewNeeds.length > 0 && (
          <ul className="list-unstyled mb-0">
            {reviewNeeds.slice(0, 6).map(({ row, need }) => (
              <li key={row.control_id} className="mb-1">
                <Link to={ownControlPath(row.control_id)}>{`${row.key} ${row.name}`}</Link>
                <span className="text-secondary">{` · ${need}`}</span>
              </li>
            ))}
          </ul>
        )}
      </HomeCard>
      <HomeCard
        title="Ask for these next"
        action={
          <Link to="/changes-to-request" className="btn btn-primary">
            Changes to request
          </Link>
        }
      >
        {requests.loading && <Loading />}
        {requests.error && (
          <p className="text-secondary mb-0">Changes to request could not be read.</p>
        )}
        {requests.data && toAsk.length === 0 && (
          <p className="text-secondary mb-0">Nothing left to ask for.</p>
        )}
        {toAsk.length > 0 && (
          <ol className="mb-0 ps-3">
            {toAsk.slice(0, 5).map((request) => (
              <li key={request.key} className="mb-1">
                {request.change}
                <span className="text-secondary">
                  {` · ${request.who_text} · clears ${plural(request.finding_count, "finding")}`}
                </span>
              </li>
            ))}
          </ol>
        )}
      </HomeCard>
      {(sent.length > 0 || recentlyDone.length > 0) && (
        <HomeCard title="Requests you sent">
          <ul className="list-unstyled mb-0">
            {sent.slice(0, 5).map((request) => (
              <li key={request.key} className="mb-1">
                {request.change}
                <span className="text-secondary">
                  {` · ${request.who_text}`}
                  {request.saved?.sent_via && ` · sent ${channelLabels[request.saved.sent_via]}`}
                  {request.saved?.sent_at && ` ${formatAge(request.saved.sent_at)}`}
                </span>
              </li>
            ))}
            {recentlyDone.map((request) => (
              <li key={request.id} className="mb-1 d-flex align-items-center gap-2">
                <Icon icon={IconCircleCheck} className="text-green" label="Done" />
                <span>
                  {request.change}
                  {request.done_at && (
                    <span className="text-secondary">{` · done ${formatAge(request.done_at)}`}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </HomeCard>
      )}
      <HomeCard title="Next steps">
        <ul className="mb-0">
          <li>
            <Link to="/evidence-items">Add evidence to a control</Link>
          </li>
          <li>
            <Link to="/governance">Add a rule to a baseline</Link>
          </li>
          <li>
            <Link to="/evidence-gaps">Close evidence gaps</Link>
          </li>
        </ul>
      </HomeCard>
    </>
  );
}

function Readiness({ framework }: { framework: string }) {
  const period = lastQuarter(new Date());
  const report = useLoad(`home:gaps:${framework}:${period.start}`, (signal) =>
    getEvidenceGaps({ framework, period_start: period.start, period_end: period.end }, signal),
  );
  const controls = report.data?.controls ?? [];
  const ready = controls.filter((control) => control.gaps.length === 0).length;
  const percent = controls.length > 0 ? Math.round((ready / controls.length) * 100) : null;
  return (
    <div className="col-md-4">
      <div className="card card-sm h-100">
        <div className="card-body">
          <div className="subheader">{frameworkLabel(framework)}</div>
          {report.loading && <Loading />}
          {report.error && <p className="text-secondary mb-0">Could not be read.</p>}
          {percent !== null && (
            <>
              <div className="h1 mb-1 tabular-nums">{`${String(percent)}%`}</div>
              <div
                className="progress progress-sm mb-2"
                role="progressbar"
                aria-label={`${frameworkLabel(framework)} readiness`}
                aria-valuenow={percent}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div className="progress-bar bg-green" style={{ width: `${String(percent)}%` }} />
              </div>
              <Link to="/evidence-gaps" className="small">
                {`${String(controls.length - ready)} of ${String(controls.length)} controls have gaps`}
              </Link>
            </>
          )}
          {report.data && percent === null && (
            <p className="text-secondary mb-0">No controls to check.</p>
          )}
        </div>
      </div>
    </div>
  );
}

/** Auditor: are we ready, and what is left? */
export function AuditReadiness() {
  const profile = useLoad("home:profile", (signal) => getProfile(signal));
  const chosen = profile.data?.frameworks ?? [];
  const shown = chosen.length > 0 ? chosen : frameworkIds.slice(0, 1);
  return (
    <>
      <p className="text-secondary">
        Controls with no evidence gaps last quarter: evidence present, fresh and readable.
      </p>
      <div className="row row-cards mb-3">
        {shown.map((framework) => (
          <Readiness key={framework} framework={framework} />
        ))}
      </div>
      <HomeCard title="Next steps">
        <ul className="mb-0">
          <li>
            <Link to="/evidence-gaps">Close evidence gaps</Link>
          </li>
          <li>
            <Link to="/assessments">Review assessments</Link>
          </li>
          <li>
            <Link to="/evidence">Export an evidence package</Link>
          </li>
        </ul>
      </HomeCard>
    </>
  );
}

/** Finance: can I close? */
export function MonthClose() {
  const periods = useLoad("home:periods", (signal) => getPeriods(signal));
  const data = periods.data;
  const last = data?.closes.find((close) => close.reopened_at === null) ?? null;
  const now = new Date();
  const previousMonth = new Date(now.getFullYear(), now.getMonth() - 1, 15)
    .toISOString()
    .slice(0, 7);
  return (
    <>
      <Rhythm done={data ? last?.month === previousMonth : undefined}>
        {`Close ${previousMonth}`}
      </Rhythm>
      <Tiles>
        <Tile label="Next month to close" value={data?.next_month ?? unknown} href="/closing" />
        <Tile
          label="Last closed"
          value={data ? (last?.month ?? "None yet") : unknown}
          footnote={last ? formatAge(last.closed_at) : undefined}
          href="/closing"
        />
        <Tile
          label="Changes after closing"
          value={data ? data.pending_adjustments.length : unknown}
          footnote="Adjustments for the next close"
          href="/closing"
        />
      </Tiles>
      <HomeCard
        title="Before you close"
        action={
          <Link to="/closing" className="btn btn-primary">
            Close the month
          </Link>
        }
      >
        <ul className="mb-0">
          <li>
            <Link to="/capex-opex">Approve CapEx/OpEx classifications</Link>
          </li>
          <li>
            <Link to="/rates">Check labor rates</Link>
          </li>
          <li>
            <Link to="/reconciliation">Reconcile hours and cost</Link>
          </li>
        </ul>
      </HomeCard>
    </>
  );
}

function stepState(done: boolean | undefined): string {
  if (done === undefined) return "Not known";
  return done ? "Done" : "To do";
}

function Step({ done, children }: { done: boolean | undefined; children: ReactNode }) {
  return (
    <li className="d-flex align-items-center gap-2 mb-1">
      <Icon
        icon={done ? IconCircleCheck : IconCircleDashed}
        className={done ? "text-green" : "text-secondary"}
        label={stepState(done)}
      />
      <span className={done ? "text-secondary" : undefined}>{children}</span>
    </li>
  );
}

/** Administrator: is Baluarte itself OK? */
export function SystemHealth() {
  const connections = useLoad("home:connections", (signal) => listConnections(signal));
  const backups = useLoad("home:backups", (signal) => getBackups(signal));
  const profile = useLoad("home:profile", (signal) => getProfile(signal));
  const assignments = useLoad("home:assignments", (signal) => listAssignments(null, signal));
  const people = useLoad("home:people", (signal) => listPeople("active", signal));
  const list = connections.data?.connections ?? [];
  const last = backups.data?.last_success ?? null;
  const steps = [
    connections.data && list.length > 0,
    profile.data?.configured,
    assignments.data && assignments.data.items.length > 0,
    people.data && people.data.items.length > 0,
  ];
  const allDone = steps.every(Boolean);
  return (
    <>
      {!allDone && (
        <HomeCard title="Set up Baluarte">
          <ol className="list-unstyled mb-0">
            <Step done={steps[0]}>
              <Link to="/connections">Connect GitLab or GitHub</Link>
            </Step>
            <Step done={steps[1]}>
              <Link to="/own-security">Choose a compliance profile</Link>
            </Step>
            <Step done={steps[2]}>
              <Link to="/governance/where-baselines-apply">Apply a baseline</Link>
            </Step>
            <Step done={steps[3]}>
              <Link to="/people">Add people</Link>
            </Step>
          </ol>
        </HomeCard>
      )}
      <HomeCard
        title="Connections"
        action={
          <Link to="/connections" className="btn">
            Manage connections
          </Link>
        }
      >
        {connections.loading && <Loading />}
        {connections.data && list.length === 0 && (
          <p className="mb-0">
            Nothing is connected yet. <Link to="/connections">Connect GitLab or GitHub</Link>
          </p>
        )}
        {list.length > 0 && (
          <ul className="list-unstyled mb-0">
            {list.map((connection) => (
              <li key={connection.id} className="d-flex align-items-center gap-2 mb-1">
                <span
                  className={`status-dot status-${freshnessColor[connection.health]}`}
                  aria-hidden="true"
                />
                <span>{connectionName(connection)}</span>
                <span className="text-secondary">
                  {connection.paused ? "· paused" : `· ${freshnessLabels[connection.health]}`}
                </span>
                <a
                  href={connection.url}
                  target="_blank"
                  rel="noreferrer"
                  className="ms-auto small"
                  aria-label={`Open ${connectionName(connection)} (opens in a new tab)`}
                >
                  <Icon icon={IconExternalLink} size="xs" />
                </a>
              </li>
            ))}
          </ul>
        )}
      </HomeCard>
      <HomeCard
        title="Backups"
        action={
          <Link to="/own-security" className="btn">
            Baluarte&apos;s own security
          </Link>
        }
      >
        {backups.loading && <Loading />}
        {backups.error && <p className="text-secondary mb-0">Backup status could not be read.</p>}
        {backups.data && (
          <p className="mb-0">
            {last
              ? `Last good backup ${formatAge(last.finished_at)}; one is due every ${String(backups.data.interval_hours)} hours.`
              : "No backup has succeeded yet."}
          </p>
        )}
      </HomeCard>
    </>
  );
}
