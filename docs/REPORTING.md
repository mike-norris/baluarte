# Reporting and navigation

Roadmap M19. Decided in [ADR-0022](architecture/ADR-0022-reporting.md).

By M18, Baluarte holds the data its reports need:
- provider inventory, rules and findings (M11–M15);
- approved time per person (M16);
- its cost and capitalization (M17);
- the plans it rolls up to (M18).

Each area has its own pages today. M19 adds the reports that read across them, and regroups navigation around the product areas.

The rules for every report:
- **Traceable:** a report shows a figure only with its definition: formula, window, sources and how far they cover the period. Every total drills down to the records and the calculation behind it.
- **Labelled:** estimates stay labelled as estimates, and data that does not exist is shown as unavailable, never as zero.
- **No people ranking:** engineering reports never rank or score people.
- **Pay restricted:** pay stays restricted as in M17 and M18.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M19.1 | Organization and fiscal dimensions: effective-dated department and cost center on people; a deployment-wide fiscal year start month, with fiscal quarters and years (migration `0068`) | Done |
| M19.2 | Report engine: dimensions, measures with formulas, windows, coverage and limitations, drill-down to source records, and the M18.5 withholding rule, shared by every report; hours and cost reports by every dimension | Done |
| M19.3 | Finance reports and exports: capitalization schedules, labor cost summaries, and budget versus actual by department, cost center and fiscal period (migration `0069`); reconciliation in fiscal periods; CSV and .xlsx exports with a checksummed manifest | Done |
| M19.4 | Engineering and security dashboards: the four DORA metrics where source data exists, review and pipeline pass rates, and findings, rule coverage, exceptions and evidence gaps over time; per project, team or initiative, never per engineer | Done |
| M19.5 | Navigation by product area, with a Reports area and in-app help for each report | Done |
| M19.6 | Acceptance: every report total drills down to its source records and calculation | Done |

## Organization and fiscal dimensions (M19.1)

- **Department and cost center:**
  - Each is a short code and name, kept as lists that administrators maintain. Entries are archived, never deleted.
  - A person has at most one of each at a time, effective-dated like schedules and approvers (M16). Past months keep the organization people had then.
  - Each line of time is grouped by the person's department and cost center on its work date.
  - Administrators set them (`settings:manage`), as they keep people (M16.1). Reports group by them under the reader's own access.
- **Fiscal year:**
  - One deployment-wide setting holds the month the fiscal year starts in (default January), with three-month quarters. Finance sets it, and changes are kept with effective dates.
  - The fiscal year is named by the calendar year it ends in.
  - Months stay the unit for timesheets, costs and closing (M16, M17). Fiscal quarters and years only group whole months, so a closed month's figures never change by being regrouped.

### As built (M19.1)

- **Tables (migration `0068`):**
  - `org_unit`: a department or cost center. The code is up to 32 letters, digits, dots, dashes or underscores, unique per kind in any case. Kind and code never change, and a unit is archived once, never deleted.
  - `person_org_unit`: a person's department or cost center from a date. No unit means none from that date. Append-only.
  - `fiscal_calendar`: the start month from the first month of a fiscal year under it. Append-only, with January before any row.
- **Rules:**
  - A department or cost center cannot take effect inside a closed month, and neither can a fiscal year start.
  - A unit is archived only when nobody is in it today or later.
  - Fiscal calendar changes go forward only, from a later date than the latest change.
  - The year before a change is cut short and flagged `short`. Fiscal years are named by the calendar year they end in; reports carry each year's first and last months, which tell a short year apart.
  - Naming a fiscal year by the year it starts in is left out.
- **API:**
  - `/api/v1/organization/units`: list for anyone signed in; add, rename (`PATCH`) and archive with `settings:manage`.
  - `POST /api/v1/people/{id}/organization`: set a department or cost center, with `settings:manage`. A person's record gains `department`, `cost_center` and `organization` (history).
  - `/api/v1/organization/fiscal-calendar`: read for anyone signed in, with `?month=` giving that month's fiscal year and quarter; set with `rates:manage` (finance).
  - Every change is audited: `org_unit.*`, `person.department_set`, `person.cost_center_set` and `fiscal_calendar.set`.
- **Pages:**
  - People gains each person's department and cost center, and a card for keeping the lists.
  - Rates gains a Fiscal year card.

## Report engine (M19.2)

- **Definitions:** each report is defined in code.
  - **Dimensions:** person, team, department, cost center, project, epic, initiative, program, portfolio, classification (CapEx or OpEx), employee or contractor, approval state, and calendar or fiscal period.
  - **Measures:** hours, amounts, counts, rates and durations, each with a formula written out.
  - **Window and filters.**
  - **Sources,** with coverage: how much of the window and scope each source covers, for example connections not collected, or months not closed.
  - **Known limitations.**
  - The API returns the definition with every result, and the page shows it.
- **Drill-down:** every figure has a drill path.
  - **Time:** the timesheet lines, with their entries and approvals.
  - **Cost:** the M17 cost lines, with their rates, exchange rates and classifications.
  - **Engineering:** the change records, deployments and issues.
  - **Security:** the findings, evaluations and evidence.
  - Drilling a total lists exactly the records it sums, with how each one counted.
- **Access:**
  - Time reports need `time:read` and follow its people scope (M16).
  - Money needs `costs:read` (finance) for lines and people, or `portfolio:costs` for aggregates. Below finance, the M18.5 withholding applies to every money figure and drill: totals from fewer than three people, or totals that would reveal one, are withheld.
  - Every report view and export is audited.
- **Hours and cost reports** by any of the dimensions above, with approval state shown: approved time only for cost; submitted and draft hours where the reader may see them, labelled.

### As built (M19.2)

- **Code:** `baluarte.reports`.
  - `definitions`: the reports, with dimensions, measures and their formulas, sources and limitations.
  - `facts`: one fact per line, with its value on every dimension as of its work date.
  - `engine`: grouping, access, withholding and drill-down.
- **Reports:**
  - `hours`: lines of the current timesheet version of each period, approved or submitted, with an approval state dimension.
  - `cost`: the reconciliation's lines (`planning.money.month_rows`): a closed month's frozen lines, or an open month's lines calculated today. It adds the classification (CapEx, OpEx, a split, Pending or Unpriced) and the worker kind from the rate's kind.
- **Dimensions:** person, team, department, cost center, project, epic, work category, initiative, program, portfolio, month, fiscal quarter and fiscal year.
  - A person in two teams counts in both, so team groups may add up to more than the total.
- **Time not yet submitted** is left out of the hours report, a narrowing of the plan above. The Timesheets page already lists missing time (M16.5).
- **Withholding below finance:**
  - Money from fewer than three people is withheld.
  - Under each parent (the total, or the first dimension's value when grouping by two), further groups are withheld, smallest first, until the withheld ones cover at least three people or none.
  - Comparing reports grouped in different orders can still narrow a withheld figure, which the definition states.
- **API:**
  - `GET /api/v1/reports`: the definitions the reader may run.
  - `GET /api/v1/reports/{key}?since=&until=&group_by=&filter=dimension:key`: whole months, up to 36, and up to two dimensions. Returns the definition, per-month coverage (source, lines, timesheets waiting, unpriced lines), the groups and the total.
  - `GET /api/v1/reports/{key}/lines`: the lines behind a figure, using the figure's keys as filters (at most 5,000).
  - Views are audited as `report.viewed` and `report.lines_viewed`.
- **Access:**
  - `hours` needs `time:read`.
  - Grouping by person needs `time:read_people` and names only the people the reader approves; administrators and finance see everyone.
  - `cost` needs `costs:read` (finance: amounts, people and how each line was priced) or `portfolio:costs` (aggregates; lines without person or amount).
- **Page:** Reports, in the Reports area (M19.5).

## Finance reports and exports (M19.3)

- **Capitalization schedule:** per month and fiscal period, CapEx and OpEx by project, epic and initiative. Closed months come from their frozen lines and adjustments; open months are labelled provisional.
- **Labor cost summary:** by person (finance only), team, department, cost center, employee or contractor, and classification.
- **Budgets by department and cost center:**
  - per fiscal period, versioned and set by finance like initiative budgets (migration `0069`);
  - budget versus actual for these and for initiatives, in fiscal periods.
- **Reconciliation:** in fiscal periods as well as months, still from the same lines (M17.5).
- **Exports:**
  - Every report exports as CSV, and as an .xlsx workbook with one sheet per table: summary, lines, rates, classifications and approvals, as the reader may see them.
  - Exports carry typed numbers and dates, the report definition, and a manifest with SHA-256 checksums, like M17.5 exports.
  - The .xlsx writer is a new pinned, hashed backend dependency.
  - Exports are audited.

### As built (M19.3)

- **Capitalization schedule** (report `capitalization`):
  - It reads the cost report's lines, plus the adjustments posted by each closed month's close.
  - Each adjustment counts in the month whose close posted it, not the month it adjusts, since closed months never change. Its lines name the month adjusted (`adjusts`) and the month posted (`posted_in`).
  - An Entry dimension separates cost lines from adjustments.
  - Presets: by project and month, by initiative and fiscal quarter, and by epic and fiscal year.
- **Labor cost summaries and reconciliation in fiscal periods** are presets of the cost report: by department or cost center and worker kind, by team and classification, and by fiscal quarter and project.
  - The reconciliation's two views sum the same lines (M17.5), so grouping by fiscal quarter and person, or by fiscal quarter and project, gives the same totals.
  - Each report definition lists its `presets`.
- **Budgets** (`org_budget`, migration `0069`):
  - Finance (`budgets:manage`) sets department and cost center budgets for periods of whole months, usually a fiscal quarter or year. They are versioned, with a reason for each change.
  - A unit's periods never overlap, and archived units take no budget.
  - `POST /api/v1/reports/budgets` sets one.
  - `GET /api/v1/reports/budgets?since=&until=` lists every current department, cost center and initiative budget overlapping the months, with three figures:
    - the cost report's hours, actual and provisional over the budget's whole period;
    - what remains;
    - the period named as a fiscal quarter or year when it is one.
  - The actual is withheld exactly where the cost report, grouped by the same kind, withholds it.
- **Exports:**
  - `GET /api/v1/reports/{key}/export?format=csv|xlsx` takes the report's own query.
  - It returns a zip holding either `summary.csv`, `lines.csv` and `coverage.csv`, or `report.xlsx` with Summary, Lines, Coverage and Definition sheets with typed numbers and dates.
  - Both also hold `definition.json`, `README.txt`, `manifest.json` (`report-manifest/v1`: the query, the total, and each file's SHA-256, bytes and rows) and `SHA256SUMS`.
  - Lines are every line behind the result, with no 5,000 cap, as far as the reader may see them. Withheld money is left empty.
  - Exports are audited as `report.exported`, with the first file's digest.
- **New dependency:** XlsxWriter 3.3.5, pinned with hashes in `requirements*.txt`.
- **Fix:** the hours report now respects `BALUARTE_TIME_PER_PERSON=false`. With it off, nobody groups hours by person.

## Engineering and security dashboards (M19.4)

- **Grouping:** per project, team (through its members' linked work) or initiative (through links), over a window. Never per engineer, and never ranked.
- **DORA metrics,** each shown only where its source data exists, otherwise marked unavailable with the reason:
  - **Deployment frequency:** successful production deployments from change evidence ([CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md)) on GitLab and GitHub, per week.
  - **Lead time for changes:** first commit, or merge request creation where commits are not read, to production deployment of the change. The median and the 85th percentile are shown.
  - **Change failure rate:** production deployments followed by an incident, rollback or revert linked to them, over all production deployments. It needs incident or revert data and is unavailable without it.
  - **Time to restore:** from an incident opening to its closing. Incidents come from the issue register, by issue type or a configured label.
- **Already collected:** review coverage and pipeline pass rates on changes.
- **Security and compliance over time:** findings opened and closed, by severity; rule coverage; exceptions active and expiring; evidence gaps; and overdue findings, from the evaluation history.
- **Drill-down:** every point lists its changes, deployments, issues or findings.

### As built (M19.4)

- **Endpoints:** `GET /api/v1/reports/dashboards/delivery` and `/security`, with `since`, `until` and `group_by` (`project`, `team` or `initiative`; anything else, including person, is refused). `GET /api/v1/reports/dashboards/{name}/items?metric=&group=&week=` lists what one figure counts, up to 500 items.
- **Access:**
  - Both dashboards need `findings:read`, which every role holds.
  - Grouping by team or initiative reads the deployment's people and plans, so only the default workspace offers it.
  - Views and drill-downs are audited as `report.viewed` and `report.lines_viewed`.
- **Window:** whole weeks, Monday to Sunday, at most a year. A week that has not started is left out, and the current week counts so far. Projects excluded from monitoring are left out.
- **Grouping:**
  - Team: the projects the team's members logged approved or submitted time on in the window. A project worked on by two teams counts in both.
  - Initiative: the most specific plan link in force on the day of each item.
  - Groups are listed by name, never ranked.
- **Delivery:**
  - *Deployment frequency:* successful production deployments recorded as change evidence, over the weeks in the window.
  - *Lead time:* from a merge request's creation, or a direct push's commit time, to the first production deployment of its commit. Shown as the median and the 85th percentile, in hours. Commits are not read, so the merge request's creation stands in for the first commit. A deployment of a tag, or of a commit older than the change history, matches no change.
  - *Change failure rate:* a deployment counts as failed when its environment later redeploys a commit it ran before it (a rollback), or when its change is reverted by a change titled `Revert "<title>"`. Incidents are not linked to deployments, so they do not count.
  - *Time to restore:* opening to closing of incidents closed in the window. An incident is a register issue of type incident, or one carrying a label listed in the new `incident_labels` change evidence setting.
  - Each metric is unavailable, with the reason, when its source (production deployments, incidents or changes) is absent.
  - *Review coverage and pipeline pass rate:* the existing checks on changes. Unknown results are counted apart, never as passes.
- **Security:**
  - Findings opened and resolved, by severity.
  - Unresolved findings, overdue findings (past the due date and without an exception), active and expiring exceptions (within 14 days), and the rule pass rate of the latest evaluation run, each taken at the end of every week. The window's figure is the last week's.
  - Rule coverage and evidence gaps, per framework's current version over the window, are shown once for the deployment, not grouped.
- **Page:** Reports → Dashboards, open to every role.
- **No migration.**

## Navigation and help (M19.5)

- **Sidebar groups** by product area, each listing what it holds today:
  - overview;
  - connections and inventory;
  - templates and bulk changes;
  - policies and findings;
  - compliance and evidence;
  - portfolios;
  - time and approvals;
  - finance and period closing;
  - reports;
  - administration.
- **Pages and access:** existing pages keep their paths, and pages a reader cannot use stay hidden as today.
- **Help:** each report has a help topic with its definitions.

### As built (M19.5)

- **Sidebar:** one group per product area, in this order:
  - **Overview:** Dashboard, Waiting for you, Manager.
  - **Connections and inventory:** Connections, Inventory.
  - **Templates and bulk changes:** Templates, Label taxonomy, Label plans, Remediation plans, Change sets.
  - **Policies and findings:** Baselines, Findings, Code changes, Controls, Exceptions.
  - **Compliance and evidence:** Issue register, Evidence items, Assessments, Evidence gaps, Evidence exports, Audit log, Baluarte compliance.
  - **Portfolios:** Portfolio, Capacity, Portfolio costs.
  - **Time and approvals:** My time, Timesheets, Issue time plans.
  - **Finance and closing:** Labor cost, Classifications, Rates, Reconciliation, Closing.
  - **Reports:** Reports, Dashboards.
  - **Administration:** Workspaces, People, Calendars, Settings.
  - **Help.**
- **Templates and Change sets** are new sidebar entries for views that were reachable only as Governance tabs. They keep their paths (`/governance/templates`, `/governance/change-sets`), and their page heading names the product area they sit in.
- **Paths and access:** every page keeps its path and its permission. Pages a reader cannot use stay hidden.
- **Current item:** the sidebar marks only the most specific matching entry, so Label plans no longer also highlights Label taxonomy. Page pretitles name the new areas.
- **Help:**
  - The guide's table of contents follows the same areas.
  - Each report and dashboard has its own topic: hours report, labor cost report, capitalization schedule, budget versus actual, delivery dashboard and security dashboard.
  - Each topic shows the definition as Baluarte states it: measures and formulas, dimensions, sources and limitations for reports, and each figure's formula for dashboards. They come from `GET /api/v1/reports` and the new `GET /api/v1/reports/dashboards`, so help never drifts from the calculation.
- **No migration.**

## Acceptance (M19.6)

The requirements' reporting workflow, as an automated test:

1. Administrators set departments and cost centers on people, and finance sets a fiscal year starting in a month other than January.
2. Time, cost and plans from M16–M18 are reported by person, team, department, cost center, project, epic, initiative, classification and approval state, in months and fiscal quarters.
3. Every total drills down to the lines it sums, and each line's figure is recalculated from its rate, exchange rate and classification.
4. The capitalization schedule and the department budget versus actual agree with the M17 reconciliation and closed months.
5. CSV and .xlsx exports hold the same figures, and their manifests verify.
6. DORA metrics are shown where deployment and incident data exists and marked unavailable where it does not, each drilling to its records. No engineer is ranked.
7. A manager sees aggregates only; a total from too few people is withheld in the report, its drill-down and its exports.

### As built (M19.6)

`backend/tests/test_reporting_acceptance.py` runs the workflow above against the API:

- **Step 1:** an administrator puts four people in two departments and two cost centers from a date. Finance starts the fiscal year in February.
- **Step 2:**
  - Hours and cost are reported by person, team, department, cost center, project, epic, initiative, program, month, fiscal quarter, fiscal year, approval state, classification and worker kind.
  - Every grouping sums to the same 6.5 hours, except teams, where a person in two teams counts in both.
  - Team, initiative and cost center groups match the plan, and the fiscal quarter is labelled from the February start.
- **Step 3:**
  - Every person-and-project group drills down to lines whose hours and amounts sum to it.
  - Each line's amount is recalculated from its rate and loaded factor, its reporting amount from the exchange rate, and its CapEx and OpEx from the approved classification.
- **Step 4:**
  - The capitalization schedule's CapEx, OpEx and provisional amounts sum to the reconciliation total.
  - The department budget shows the cost report's actual and provisional amounts, and what remains.
  - After the month closes, the schedule reads the frozen lines and matches the close's totals.
- **Step 5:** the CSV and .xlsx exports carry the same total, and every digest in both manifests and in SHA256SUMS verifies.
- **Step 6:**
  - With a deployment recorded, deployment frequency and lead time are shown by initiative and drill down to the change.
  - Time to restore is unavailable, with the reason, because there are no incidents.
  - Grouping by person is refused.
- **Step 7:**
  - A manager's department report withholds the one-person department, and the other department so the first cannot be derived.
  - The manager's drill-down shows no person or amount.
  - The manager's export leaves withheld amounts empty, names no one and still verifies.
  - Withheld budget lines show no actual.
- **Audit:** each step is audited.
- **Definitions:** a second test checks that every report and dashboard states its formulas, sources and limitations, as help shows them.

M19 is done.
