# Time tracking

Baluarte reads the time people log in GitLab, and the estimates on issues, so managers can see effort across groups, projects, labels, milestones and tags without a separate timesheet tool. Time per person is personal data, so it is handled more tightly than configuration evidence ([ADR-0010](architecture/ADR-0010-time-tracking-personal-data.md)).

Implemented in `backend/src/baluarte/integrations/gitlab/timelogs.py` (collection), `backend/src/baluarte/timetracking/` (settings, summaries and timecards) and `backend/src/baluarte/api/v1/time.py`, with migrations `0023` and `0024`.

Time is effort data. It is never mapped to a control, never judged by a rule and never a finding.

Native time, timers, timesheets and their approval are planned in [TIME_CAPTURE.md](TIME_CAPTURE.md) (roadmap M16).

## Collection

The `gitlab.collect_time` job runs after each project discovery, as a collection run of kind `time`, for every active, unarchived project in monitoring scope ([MONITORING_SCOPE.md](MONITORING_SCOPE.md)). Every request is a `GET` with the read-only token.

| What | Request |
|---|---|
| Time logs | GraphQL `project(fullPath) { timelogs(startTime, endTime, first: 100, after) { pageInfo nodes { id spentAt timeSpent summary user { username name } issue { iid labels milestone } mergeRequest { iid labels milestone } } } }`, sent as a `GET` to `/api/graphql` with `query` and `variables` parameters. |
| Estimates | `GET /projects/:id/issues?scope=all&updated_after=...&order_by=updated_at`, reading each issue's `time_stats.time_estimate` and `time_stats.total_time_spent`, state, labels and milestone. |
| Issue context | GraphQL `project(fullPath) { workItems(iids, first: 50) { nodes { iid title webUrl workItemType widgets { ... on WorkItemWidgetHierarchy { parent ancestors } ... on WorkItemWidgetMilestone ... on WorkItemWidgetTimeTracking { timeEstimate } ... on WorkItemWidgetLabels { labels } ... on WorkItemWidgetIteration { iteration } } } } }`, sent as a `GET`, for the issues with time logged in GitLab or recorded in Baluarte. |
| Merge request issues and labels | `GET /projects/:id/merge_requests/:iid/closes_issues` and `GET /projects/:id/merge_requests/:iid` for each merge request with time logged in GitLab or recorded in Baluarte (M29.2; the merge request's own labels from M29.5). |
| Epic labels | GraphQL `group(fullPath) { workItems(iids, first: 50) { nodes { iid title webUrl widgets { ... on WorkItemWidgetLabels { labels } } } } }`, sent as a `GET`, for the epics above those issues and the epics time was recorded on; epics GitLab does not return as work items are asked for as legacy epics, `group(fullPath) { epics(iids) { nodes { iid title webUrl labels } } }`. |
| Display names | Each log's `user { name }`; for a person with no log read again, `GET /users?username=...`. |
| Closed issues | `GET /projects/:id/issues?scope=all&state=closed` on a project's first read, then `GET /projects/:id/issues?scope=all&updated_after=...` in any state: labels, `time_stats`, `merge_requests_count`, `closed_at`. |
| Commits on closed issues | `GET /projects/:id/issues/:iid/notes`, only for a closed issue with no time spent and no merge request, looking for the system notes "mentioned in commit" or "mentioned in merge request". |

**Windows.** A project's first collection reads time spent in the last `lookback_days` (default 180). Later collections read from `reread_days` ago (default 30) to now, so a log deleted in GitLab within that window is noticed: an entry GitLab no longer returns is marked `removed_at`, not deleted, and a log that comes back is restored. A log backdated further than `reread_days` before the last collection is picked up only if it is later edited into the window. Results are also filtered by `spentAt` in Baluarte, because GitLab's date filters on time logs have been inexact on some versions. Issue estimates are read incrementally by `updated_after`, with a five-minute overlap. Each project's progress is kept in `time_cursor`.

**Summaries are never stored.** The text written with a log can hold anything, so Baluarte keeps only its SHA-256 (`summary_sha256`), in the time entry and in the observation payload. The API never returns it.

**Unknown is not zero.** Each read is an observation (`GET /api/graphql project.timelogs` or `GET /projects/:id/issues (time_stats)`). A read GitLab refuses (`forbidden`), a project it does not return (`not_found`) or a field it does not know (`unsupported`) is recorded with that status, stored entries are left as they were, and the run is `partial`. A `401` stops the collection; projects not yet read are recorded as `failed`. A run that reads no project's time logs fails.

**Issue context.** For timecards, Baluarte reads where each issue with logged time sits in GitLab's planning: its work item type and title, its parent, its top-level ancestor (the first of its ancestors; usually an epic), milestone, iteration and estimate. An issue's context is read when it has none yet, when the issue was updated since the last read, and at least once a day otherwise (`CONTEXT_MAX_AGE`), at most 1,000 issues per project and collection. On a GitLab without iterations (GitLab Free), the query is sent again without the iteration widget and iterations are recorded as `unsupported`, not as none. A GitLab without work items leaves the context unknown (`unsupported`), and timecards show the milestone recorded with each log instead. Each read is an observation (`GET /api/graphql project.workItems`). The context includes the issue's own labels, which the label map reads ([LABOR_COST.md](LABOR_COST.md#label-map-m29)).

**Merge request issues** (M29.2). After the projects and before the epics, Baluarte asks GitLab which issues each merge request with time closes, keeping those of its own project, so its time can follow them when it has no mapped label. A merge request is read when it has never been, and again once a day (`merge_requests.MAX_AGE`), at most 200 per collection. The issues it closes have their context and labels read with the project on the next collection. A refused read is recorded as an observation with that status (`GET /projects/:id/merge_requests/:iid/closes_issues`), and the merge request's time stays as not read. From M29.5 the merge request itself is read too, for its own labels, so time recorded in Baluarte on it (which carries no labels) is classified by them; if that read is refused, only its labels stay unknown (counted as `labels_unread`), and time logged in GitLab keeps the labels of its time log.

**Epic labels** (M29.1). After the projects, Baluarte reads the title and labels of each epic that is the top-level ancestor of an issue it has context for, and of each epic time was recorded on in Baluarte, when the epic's group is in the inventory. An epic is read when it has never been, and again once a day (`epics.MAX_AGE`), at most 500 per collection. Epics are read as group work items; those GitLab does not return that way, or all of them on a GitLab without group work items, are read as legacy epics. A group GitLab refuses or does not return leaves its epics unknown, recorded as an observation with that status (`GET /api/graphql group.workItems`); the label map shows them as not read, never as unlabelled.

**Display names.** Each log's author is read with their display name, and every entry of that person takes the current name. A person with no log in the re-read window is looked up with `GET /users?username=...`, at most 50 per collection.

The capability probe `timelogs.read` runs the smallest timelogs query on the sample project.

### GitLab API notes

- GraphQL queries can be sent with `GET` (`/api/graphql?query=...&variables=...`); Baluarte's client always does, so collection stays read-only.
- `Project.timelogs` takes `startTime`/`endTime` (older documentation shows `startDate`/`endDate`). It is available on every tier.
- A user who is not an administrator must filter time logs by project, group or username; querying through `project(fullPath)` satisfies that.
- GitLab checks permission on each log after paging, so a page can hold fewer nodes than asked for. Baluarte follows `pageInfo.hasNextPage` rather than counting nodes.
- The documentation does not say in which version every Timelog field appeared. A field this GitLab does not know makes the read `unsupported` rather than failing the run.
- `time_stats` on the issues REST API returns seconds. Merge requests carry no estimate in Baluarte's figures.
- A work item's `ancestors` are listed from the top down, so the first is the top-level one. `workItems(iids:)` takes at most 100 IIDs; Baluarte asks for 50 at a time.
- An issue with no estimate reports `timeEstimate: 0`; timecards show it as no estimate.
- Time taken back with `/spend -1h`, or by resetting time spent, is a log with negative `timeSpent`. A log deleted in GitLab is no longer returned at all.

## Data

| Table | Holds |
|---|---|
| `time_entry` | One row per GitLab time log (`timelog_id`, the GitLab global ID): project, `username`, `user_name` (display name), `spent_at`, `seconds`, issue or merge request IID, its labels and milestone at collection, `summary_sha256`, the observation, `removed_at`. |
| `issue_estimate` | Per project and issue IID: state, `estimate_seconds`, `spent_seconds`, labels, milestone, `issue_updated_at`, the observation. |
| `issue_context` | Per project and issue IID with logged time: work item type, title and URL, parent and top-level ancestor (type, reference, title), milestone, `iteration_status` and iteration, `estimate_seconds`, `labels`, the observation, `read_at`. |
| `epic_context` | Per group and epic IID: title, URL, `labels`, the observation, `read_at` (M29.1). |
| `merge_request_context` | Per project and merge request IID with time: `closes_issue_iids` (issues of the same project it closes), `labels` (its own, NULL until read; M29.5, migration 0091), the observation, `read_at` (M29.2). |
| `closed_issue` | Per project and issue IID, each closed issue: type, title and URL, labels, `estimate_seconds`, `spent_seconds`, `merge_requests_count`, `closed_at`, `issue_updated_at`, `commits` and `commits_for`, the observation, `read_at`. A reopened issue's row is removed. |
| `issue_plan` | Plans of the time rules on closed issues: the plan document and digest, lifecycle and apply progress (see [Closed issues](#closed-issues)). |
| `time_cursor` | Per project: `history_since`, `last_spent_at`, `issues_updated_after`, `closed_updated_after`. |

## Summaries

`GET /time/summary` (`time:read`: administrators, managers, analysts, auditors) sums time spent in `[from, to]` (whole days, by default the last 30, at most three years) and never names a person.

| `by` | Rows |
|---|---|
| `project` | Each project. |
| `group` | Each top-level group; with `group`, each child group of it, plus the group itself for its own projects. |
| `label` | Each label of the issue or merge request. An entry counts under every label it has, so rows can add up to more than the total; entries without labels are `(no label)`. |
| `milestone` | Each milestone; `(no milestone)` otherwise. |
| `week` | Each week, Monday to Sunday (UTC). |
| `tag:<key>` | Each value of the tag key; `(none)` for projects without it ([TAGS.md](TAGS.md)). |

Filters: `group` (full path, subgroups included), `project` (GitLab ID), repeatable `tag=key:value`, `label`, `milestone`. Only projects in monitoring scope count, and removed entries never do. `estimate_seconds` of a row is the estimate of every issue with time logged under that row in the period, each issue once.

```json
{
  "by": "project",
  "period": {"from": "2026-10-08", "to": "2026-11-07"},
  "rows": [
    {"key": "100", "label": "acme/team/web", "spent_seconds": 6000, "estimate_seconds": 10800,
     "issues": 1, "entries": 3}
  ],
  "totals": {"key": "", "label": "Total", "spent_seconds": 7500, "estimate_seconds": 14400,
             "issues": 3, "entries": 5},
  "per_person_enabled": true,
  "collected_at": "2026-11-06T20:00:00Z"
}
```

## Time per person

`GET /time/people` (time per person, with the same filters) and `GET /time/people/{username}` (one person's entries, newest first, `limit` up to 200 and `after` for the next page, removed entries included) need all of:

1. `time:read_people`: administrators and managers only;
2. the deployment switch `BALUARTE_TIME_PER_PERSON` not `false` (default `true`); otherwise `403 per_person_disabled` for everyone, administrators included;
3. a manager scope ([MANAGER_SPACE.md](MANAGER_SPACE.md)): a manager sees only projects under the groups assigned to them (`403 out_of_scope` without any); administrators see every project. A `group` or `project` filter reaching outside the manager's scope is refused with `403 out_of_scope`, not silently narrowed.

Every per-person read is audited as `time.people_viewed` with the filters asked for (`from`, `to`, `group`, `project`, `tags`, `label`, `milestone`, `username`, `after`), never with what was returned.

```json
{
  "username": "dev1",
  "period": {"from": "2026-10-08", "to": "2026-11-07"},
  "items": [
    {"id": "gid://gitlab/Timelog/812", "project": {"gitlab_id": 100, "path": "acme/team/web"},
     "spent_at": "2026-11-03T09:00:00Z", "seconds": 3600, "issue_iid": 7,
     "merge_request_iid": null, "labels": ["bug"], "milestone": "M1", "removed_at": null}
  ],
  "next_after": null
}
```

## Timecards

`GET /time/timecard` lists each time log in `[from, to]` (whole days, by default the last 30, at most three years) with:

| Column | From |
|---|---|
| Developer, Username | The log's author: display name and username. |
| Date | The day the time was spent (UTC). |
| Minutes | The time spent; negative for time taken back in GitLab, and for removed rows. |
| Entry | `Logged`, or `Removed`: see below. |
| Project (top-level epic) | The issue's top-level ancestor, usually an epic. |
| Parent | The issue's parent: an epic, or an issue for a task. |
| Issue, Issue title | `#iid` for an issue or `!iid` for a merge request, with the issue's title and link. |
| Milestone, Iteration | The issue's milestone and iteration now; a cadence and its dates when an iteration has no title. |
| Estimate (minutes) | The issue's time estimate; empty when it has none. |
| Repository | The GitLab project. |

**Removed time balances.** A log deleted in GitLab keeps its `logged` row and gets a `removed` row on the same date with the negative of its minutes, and the date Baluarte noticed (`removed_on`). The period then adds up to the time that stands, and a timecard printed before the removal can be reconciled with one printed after. `totals` gives the net `minutes`, `logged_minutes` and `removed_minutes`; `removed=false` leaves removed logs out altogether.

**Filters and sorting.** `group`, `project` and `tag` as for summaries, repeatable `person` (username), and `milestone`, `iteration`, `parent` and `top` matching the shown text exactly, with `(none)` for an empty value. `sort` lists columns (`date`, `developer`, `username`, `minutes`, `entry`, `removed_on`, `top`, `parent`, `work_item`, `title`, `milestone`, `iteration`, `estimate_minutes`, `repository`), each descending with a leading `-`; empty values sort last either way. The default is `date,developer`. A timecard of more than 20,000 rows is refused with `422 too_many_rows`: choose a shorter period or a person.

**Downloads.** `format=csv` and `format=html` return the same rows as an attachment named `timecard-<from>-<to>.csv` or `.html`. In CSV, text a spreadsheet would read as a formula starts with an apostrophe; minutes stay numbers. The HTML file is a standalone page with the filters, totals, minutes per developer and the table, which can be sorted by clicking a heading and filtered by text.

**Access.** The same as time per person: `time:read_people`, the deployment switch, and the manager scope. A view is audited as `time.timecard_viewed` and a download as `time.timecard_exported` with its format, both with the filters and sort asked for, never the rows.

In the web interface, **Manager → Timecard** shows the timecard with these filters, sortable columns (sorting in the page does not read the timecard again), totals and minutes per developer, and the two downloads.

## Closed issues

Every closed issue should account for its time. Two rules apply to closed issues of the covered types (`rule_issue_types`, by default `issue` and `task`) in active, unarchived projects in monitoring scope:

- **Missing time.** A closed issue with commits and no time spent gets the `missing_time_label` (default `missing-time`). Commits means a merge request closes it or is linked to it (`merge_requests_count` > 0), or a system note says a commit or merge request mentions it. Once time is logged on it, the label is removed.
- **Estimate from time spent.** A closed issue with time spent and no estimate gets the total time spent, rounded up to `estimate_round_minutes` (default 30), as its estimate: 10 minutes spent becomes a 30-minute estimate, 31 minutes becomes 1 hour. An existing estimate is never changed or removed.

**Reading.** The time collection reads each project's closed issues after its time logs, all of them the first time and then those updated since, with a five-minute overlap; an issue reopened since is dropped. The notes of an issue with no time and no merge request are read once to look for commit mentions, and again only after the issue is updated, at most 1,000 issues per project and collection (`commits` is `unknown` until then). An issue with time spent is not checked (`not_checked`), since neither rule needs it. Each read is an observation (`GET /projects/:id/issues (closed)` and `GET /projects/:id/issues/:iid/notes (mentions)`).

**Plans ([ADR-0011](architecture/ADR-0011-issue-time-writes.md)).** The rules change GitLab only through an approved issue plan:

1. `GET /issue-plans/preview` (`findings:read`) counts the labels a plan would add or remove and the estimates it would set, from the closed issues as last read.
2. `POST /issue-plans` (`remediation:plan`) builds a draft from the stored closed issues in `scope.groups` (every monitored project when empty). It checks with the read-only token which projects define the label, on the project or a group above it (`GET /projects/:id/labels?include_ancestor_groups=true&search=...`). Issues in a project that does not are listed as manual items, so GitLab never creates the label as a side effect; so are issues whose commits are still unknown. At most 5,000 steps.
3. The plan is submitted, then approved by someone else with `remediation:approve` naming the digest they reviewed, or self-approved while review is off. It expires after 24 hours. A trigger keeps the plan document unchanged and rejects deletes.
4. `POST /issue-plans/:id/apply` (`remediation:plan`) needs `BALUARTE_ISSUE_WRITES=true` (default `false`) and the write token stored on the Settings page (the label write token, with the `api` scope). The `gitlab.apply_issue_plan` job reads each issue with the read-only token first: a change already in place is `skipped`; an issue that changed since the plan (reopened, time logged or removed, an estimate set meanwhile, the label no longer defined) is `stale` and left alone. Otherwise it sends the write once with the write token, never retried: `PUT /projects/:id/issues/:iid` with `add_labels` or `remove_labels`, or `POST /projects/:id/issues/:iid/time_estimate` with `duration`. It reads the issue back. A refused write, a failed read or a read-back that does not match stops the plan. Each write is audited as `issues.write`, the plan's lifecycle as `issues.plan_*`, and a time collection is queued afterwards.

In the web interface, **Labels → Closed issue time** shows the rules, what a plan would change now, and the plans; each plan shows its steps with links to the issues, the issues to fix by hand, and its review and apply progress.

## Exports

An evidence export (`POST /evidence/exports`) leaves time out unless its scope sets `include_people: true`. That needs `time:read_people` as well as `evidence:export`, the switch on and a manager scope (administrators: every project); the export then adds `time_entries` (no summaries), its manifest gains `time_people: {included, projects, entries, timesheet_people, timesheets, timesheet_lines}` and a limitation; it also adds every submitted timesheet version and its lines (administrators: everyone's; a manager: the people they approve, whole) ([TIME_CAPTURE.md](TIME_CAPTURE.md#acceptance-m166)), and the request is audited as `time.people_exported` besides `evidence.exported`. Audit-period evidence packages never include time per person.

## Settings and retention

`GET /settings/time` (`time:read`) and `PUT /settings/time` (`settings:manage`, audited as `settings.time_tracking_updated`):

| Setting | Range | Default |
|---|---|---|
| `lookback_days` | 1 to 730 | 180 |
| `reread_days` | 1 to 90 | 30 |
| `retention_days` | 30 to 3650, or `null` | `null`: as long as evidence |
| `missing_time_label` | a label name without commas | `missing-time` |
| `estimate_round_minutes` | 5 to 480 | 30 |
| `rule_issue_types` | `issue`, `task`, `incident` | `issue`, `task` |

The response also carries `per_person_enabled`, which comes from the deployment and cannot be changed through the API.

The daily retention job deletes time entries spent, and estimates last read, before the shorter of `retention_days` and the evidence retention period. Legal hold deletes nothing. Closed issues are kept as current state: an unchanged issue is not read again, and the observation it was last read from is kept with it.
