# Portfolio planning

Roadmap M18. Decided in [ADR-0021](architecture/ADR-0021-portfolio-planning.md).

M16 gave Baluarte approved time per person ([TIME_CAPTURE.md](TIME_CAPTURE.md)), and M17 priced it ([LABOR_COST.md](LABOR_COST.md)). M18 adds plans to that time. Managers group provider work into initiatives under programs and portfolios, and track milestones, dependencies, risks and delivery. Initiatives are staffed from teams with dated capacity, and finance sets their budgets. Each initiative then shows the approved time, budget and labor cost behind it.

Provider data is read, never written. GitLab and GitHub remain the systems of record for the work itself. Baluarte holds the plans and links them to that work, and it reads delivery status from the providers. Estimates are kept apart from observed data. A plan never becomes an actual, and a link never moves time between initiatives without a record.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M18.1 | Planning structure: portfolios, programs and initiatives (fixed levels), milestones, owners, priorities, target dates and product labels; `portfolio:read` and `portfolio:manage` (migration `0063`) | Done |
| M18.2 | Links to provider work: GitLab and GitHub projects, epics, issues and merge or pull requests linked to initiatives and milestones, one initiative per work item; delivery status read from the providers (migration `0064`) | Done |
| M18.3 | Dependencies, risks and assumptions: between initiatives and milestones, with cycle checks, owners and status; delivery status per initiative (migration `0065`) | Done |
| M18.4 | Teams, capacity and allocations: teams as dated sets of people; capacity from calendars and leave; allocations per person or team, initiative and month, with over-allocation shown (migration `0066`) | Done |
| M18.5 | Time, budgets and cost: approved time attributed to initiatives through their links; versioned initiative budgets set by finance; estimated cost from allocations; budget versus actual; cost aggregates for managers (migration `0067`) | Done |
| M18.6 | Acceptance: the requirements' portfolio workflow end to end | Done |

## Planning structure (M18.1)

- **Fixed levels:**
  - A portfolio holds programs.
  - A program holds initiatives.
  - An initiative holds milestones.
  - Each record has exactly one parent, so roll-ups add up without double counting.
  - Products are labels on initiatives (an initiative can carry several), used to filter and group, never to roll up money.
- **Fields:**
  - every level: a name, description, owner (an app user), state (`proposed`, `active`, `on_hold`, `done` or `cancelled`), priority, start date and target date;
  - milestones also: a due date and a state of their own.
  - Changes are kept as history: who changed what and when, with an optional reason. A target date that moves is visible as moved, not overwritten silently.
- **Permissions:**
  - `portfolio:read`: every role except auditor, which keeps its evidence-only view.
  - `portfolio:manage`: admin and manager.
  - Deployment-wide, from the default workspace, like people and time.
- **Pages:** a Portfolio page under a new Planning group in the sidebar, with the tree and each initiative's detail.

### As built (M18.1)

- **Tables (migration `0063`):**
  - `plan_item` holds every level, with `level` and `parent_id`. A trigger checks that the parent is the level above, refuses deletes, and keeps an item's level and creator.
  - `plan_item_change` keeps each changed field's value before and after, the reason, who and when. It is append-only.
  - `product` labels have case-insensitive unique names and are archived, never deleted.
  - `plan_item_product` attaches products to initiatives.
- **Moving:** an item can move to another parent of the same level above (an initiative to another program). The move is kept as a `parent_id` change.
- **Changing:** only the fields sent change, each recorded with the optional reason. A description, owner or date can be cleared, but a name, state, priority or parent cannot. Sending what is already there is refused as `unchanged`.
- **Products:** label initiatives only. An archived product cannot be added, and a change of labels is kept as a `products` change.
- **Audited:** `plan_item.created`, `plan_item.changed`, `product.created` and `product.archived`.
- **The Portfolio page** (Planning in the sidebar) shows the tree, adds items, changes state and target dates with a reason, labels initiatives and shows each item's history.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/portfolio/items` | `portfolio:read` | Every item, for the tree; `include_closed=false` leaves out done and cancelled |
| `GET /api/v1/portfolio/items/{id}` | `portfolio:read` | The item, its children and its history |
| `POST /api/v1/portfolio/items` | `portfolio:manage` | `level`, `parent_id`, `name`, `description`, `owner_user_id`, `state`, `priority`, `start_on`, `target_on`. 422 `parent`, `dates`, `owner` |
| `PATCH /api/v1/portfolio/items/{id}` | `portfolio:manage` | Any of the fields, and `reason`. 409 `unchanged` |
| `PUT /api/v1/portfolio/items/{id}/products` | `portfolio:manage` | `product_ids`, `reason`. 422 `level`; 409 `archived`, `unchanged` |
| `GET`, `POST /api/v1/portfolio/products`; `POST .../{id}/archive` | read, manage | Product labels. 409 `taken` |

## Links to provider work (M18.2)

- **What links:** GitLab and GitHub projects, epics (GitLab), issues, and merge or pull requests, from any connection, named by the references M16 resolves (`group/project`, `group/project#12`, `group&5`, `owner/repo#12`).
- **One initiative per work item at a time:**
  - A project, epic or issue links to at most one initiative.
  - Time and delivery for a work item come from its most specific link: issue, then epic, then project. An issue linked directly is counted there, even if its project links elsewhere.
  - Links are effective-dated and ended rather than deleted, so a report for a past month uses the links in force then.
- **Milestones** link the same way, within their initiative's work.
- **Delivery status is read, never written:**
  - open and closed issues;
  - merged and open merge or pull requests;
  - epics' progress where the provider reports it;
  - each figure with its observation time.
  - Unknown and stale stay unknown and stale (inaccessible projects, connections not yet collected).
- **Field ownership is explicit:** Baluarte owns plans (dates, owners, priorities, states); providers own work (titles, states, assignees). Nothing is synchronized back.

### As built (M18.2)

- **`plan_link` (migration `0064`):**
  - Each link holds the work's key (`project:<id>`, `epic:<group id>:<iid>`, `issue:<project id>:<iid>` or `merge_request:<project id>:<iid>`), its connection, the reference as entered, and the dates it is in force (`effective_from` to `effective_to`, inclusive).
  - A partial unique index allows one open link per key and scope (initiative or milestone).
  - A trigger lets an open link be ended once, and refuses rewrites and deletes.
- **References** resolve against the inventory as time records do, on GitLab and GitHub alike: `group/project`, `group&5`, `group/project#12` and `group/project!3` (pull requests use `!` too). A path on more than one connection needs `connection_id`. Forms find them by title with the work item search (M21.3, [Forms and actions](FORMS_AND_ACTIONS.md#as-built-m213)); a reference typed in full still works.
- **Adding a link:**
  - The work must not be linked already (409 `linked`, naming where it is).
  - A new link for work linked before starts after the earlier link ended (409 `overlap`).
  - A milestone links only work its initiative holds on that date (409 `outside_initiative`).
- **Ending a link** needs a reason and the last day it counts. The day before it started withdraws it.
- **Placement** (`initiative_for`, used by M18.5 for time):
  - the most specific link in force on the day: the issue, then the issue's epic as last read, then the project;
  - for merge requests, the merge request, then its project.
- **Delivery** counts each issue and merge request only where it is placed:
  - open and closed issues from the issue register;
  - merged merge or pull requests from change evidence (for a linked project, those merged since the link started);
  - issues never read and linked merge requests not seen merged, as unknown;
  - the latest read time;
  - notes where coverage is partial: a linked project with no issues read, and an epic's issues, which are known only once time is logged on them.
- **Audited:** `plan_link.added` and `plan_link.ended`.
- **The Portfolio page** lists an initiative's or milestone's links, links and ends work, and shows delivery.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/portfolio/items/{id}/links` | `portfolio:read` | `include_ended` |
| `POST /api/v1/portfolio/items/{id}/links` | `portfolio:manage` | `reference`, `connection_id`, `effective_from` (default today), `reason`. 422 `level`, `reference`; 409 `unknown_item`, `ambiguous`, `linked`, `overlap`, `outside_initiative` |
| `POST /api/v1/portfolio/links/{id}/end` | `portfolio:manage` | `effective_to`, `reason`. 409 `ended`; 422 `dates` |
| `GET /api/v1/portfolio/items/{id}/delivery` | `portfolio:read` | `on` (default today) |

## Dependencies, risks and assumptions (M18.3)

- **Dependencies** between initiatives or milestones, typed `blocks` or `relates`. A `blocks` cycle is refused. A dependency on work not yet done past its due date is flagged.
- **Risks:** a title, owner, likelihood and impact (low, medium or high), mitigation, state (`open`, `mitigated`, `accepted` or `closed`) and a review date. Accepting a risk needs a reason.
- **Assumptions:** stated per initiative, with an owner and a check-by date, and marked held or broken.
- **Delivery status per initiative:**
  - a manager's own status (`on_track`, `at_risk` or `off_track`) with a note;
  - shown beside what the providers report and the milestones' dates;
  - never computed into a single score.

### As built (M18.3)

- **Migration `0065`:**
  - `plan_dependency`: an initiative or milestone depends on another, `blocks` or `relates`. There is one open dependency per pair. It is ended once with a reason and never deleted (trigger).
  - `plan_risk` and `plan_assumption` are never deleted, and keep their item and creator (trigger).
  - Each field changed on a risk or assumption is kept in `plan_record_change` with who, when and an optional reason (append-only).
  - `plan_status`: a manager's status reports on an initiative (append-only). The latest is current.
- **Dependencies:**
  - Adding a `blocks` dependency that closes a cycle is refused (409 `cycle`). Additions are serialized by an advisory lock, so two at once cannot form one.
  - A `blocks` dependency is flagged `late` when the work it needs is neither done nor cancelled and its target date has passed. This is computed when read.
- **Risks** belong to initiatives and milestones.
  - Accepting a risk needs `state_reason` (422), and an accepted risk keeps it.
  - `review_due` is set when an open or accepted risk's review date has come.
- **Assumptions** belong to initiatives. `check_due` is set when an open assumption's check-by date has come.
- **Standing** (`GET …/items/{id}/standing`, initiatives only) shows these side by side, never combined into a score:
  - the status reports, latest first;
  - delivery as the providers report it (M18.2);
  - the milestones' target dates, with any past target flagged;
  - open dependencies;
  - the count of open risks and broken assumptions.
- **Audited:** `plan_dependency.added`/`.ended`, `plan_risk.created`/`.changed`, `plan_assumption.created`/`.changed` and `plan_status.reported`.
- **The Portfolio page** shows and manages status, dependencies, risks and assumptions on an initiative's or milestone's panel.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET`/`POST /api/v1/portfolio/items/{id}/dependencies` | read / manage | `depends_on_id`, `kind`, `reason`. 409 `exists`, `cycle`; 422 `level`, `depends_on` |
| `POST /api/v1/portfolio/dependencies/{id}/end` | `portfolio:manage` | `reason`. 409 `ended` |
| `GET`/`POST /api/v1/portfolio/items/{id}/risks`, `PATCH /api/v1/portfolio/risks/{id}` | read / manage | Only the fields sent change; 422 `state_reason` |
| `GET`/`POST /api/v1/portfolio/items/{id}/assumptions`, `PATCH /api/v1/portfolio/assumptions/{id}` | read / manage | Initiatives only |
| `POST /api/v1/portfolio/items/{id}/status` | `portfolio:manage` | `status`, `note`. Initiatives only |
| `GET /api/v1/portfolio/items/{id}/standing` | `portfolio:read` | Initiatives only |

## Teams, capacity and allocations (M18.4)

- **Teams** are named sets of M16 people with dated membership, and have a lead.
- **Capacity:**
  - a person's expected minutes from their work calendar (M16.2), less approved leave, per month;
  - a team's capacity is the sum of its members' capacity for the days they are members.
- **Allocations:**
  - a share (percent) of a person or a team per initiative per month, entered by managers;
  - more than 100 % of a person's capacity in a month is shown as over-allocation, not refused.
- **Estimates stay estimates:**
  - Allocations and the hours derived from them are labeled as plans.
  - Approved time is the only actual.
  - Each report shows both, side by side.

### As built (M18.4)

- **Migration `0066`:**
  - `team`: unique name (case-insensitive) and an optional lead. Archived, never deleted (trigger).
  - `team_member`: a person on a team from `start_on` to `end_on`, inclusive. A person's memberships of one team never overlap. Ended once, never deleted (trigger).
  - `plan_allocation`: a share of a person or a team (exactly one) for an initiative in a month (`month` is the first day), from 1 to 100 percent.
    - There is one current allocation per initiative, month and person or team.
    - Setting another share withdraws the current one and adds the new one; withdrawn rows stay.
    - Rows are never rewritten or deleted (trigger).
- **Capacity** per person per day:
  - the work schedule's minutes, less holidays of the calendar followed (M16.2), less approved leave, never below zero;
  - summed per month;
  - for a team, summed over each member's days of membership.
- **Planned minutes:**
  - a person allocation is its percent of the person's capacity;
  - a team allocation is its percent of each member's capacity on their member days.
  - A person is over-allocated when their planned minutes exceed their capacity. This is shown, never refused.
- **Approved minutes** are the person's approved time worked in the month (leave excluded). They are shown beside the plan as the actual.
- **Access:**
  - Teams and allocations are readable with `portfolio:read`.
  - The month plan (capacity, planned and approved minutes per person) and the people picker need `portfolio:manage`, because they show people's leave and time.
- **Audited:** `team.created`/`.changed`/`.archived`, `team_member.added`/`.ended` and `plan_allocation.set`/`.withdrawn`.
- **The Capacity page** (Planning, administrators and managers) shows the month plan, sets and withdraws allocations, and manages teams.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/portfolio/teams` | `portfolio:read` | `include_archived` |
| `POST /api/v1/portfolio/teams`, `PATCH …/teams/{id}`, `POST …/teams/{id}/archive` | `portfolio:manage` | 409 `name`, `archived` |
| `POST …/teams/{id}/members`, `POST …/members/{id}/end` | `portfolio:manage` | 409 `member`, `ended` |
| `GET /api/v1/portfolio/allocations` | `portfolio:read` | `month`, `item_id`; current allocations |
| `POST …/items/{id}/allocations`, `POST …/allocations/{id}/withdraw` | `portfolio:manage` | 422 `level`, `whom`, `percent`; 409 `closed`, `archived`, `withdrawn` |
| `GET /api/v1/portfolio/capacity?month=` | `portfolio:manage` | The month plan |
| `GET /api/v1/portfolio/people` | `portfolio:manage` | Active people, for teams and allocations |

## Time, budgets and cost (M18.5)

- **Time per initiative:**
  - approved timesheet lines whose work links to the initiative on the work date (most specific link wins), so each line counts towards one initiative at most;
  - time on unlinked work is reported as unassigned.
- **Budgets:**
  - per initiative and period (a month or a range of months), in hours, in the reporting currency, or both;
  - set by finance, with versions: a change is a new version with a reason, and earlier versions stay readable.
- **Cost:**
  - Actual cost per initiative sums the M17 cost lines of its time, so it agrees with the M17.5 reconciliation by project and epic.
  - Estimated cost multiplies allocated hours by the rates in force. It is the `estimated` amount state reserved in M17, and never mixed into actual totals.
- **Budget versus actual:** per initiative and month, for hours and amounts, with provisional and unpriced amounts and missing time shown. Roll-ups go up to programs and portfolios.
- **Who sees money:**
  - Finance (`costs:read`) sees everything, including lines.
  - Managers get a new permission, `portfolio:costs`. It shows an initiative's total cost, its CapEx and OpEx split, and its budget versus actual, but never lines, people or rates.
  - A total drawn from fewer than three people is withheld and marked as such, so no one's pay can be inferred. The same rule applies when a total differs from another visible total by fewer than three people.
  - Viewing cost aggregates is audited.

### As built (M18.5)

- **`plan_budget` (migration `0067`):** an initiative's budget for a period of months, in hours, in the reporting currency, or both.
  - A change is a new version of the same period with a reason; the latest version is current.
  - Periods of one initiative never overlap (409 `overlap`).
  - Append-only (trigger).
  - Amounts need a reporting currency and are rounded to its minor unit.
- **Placement:** each approved timesheet line is placed by `links.placed` on the initiative linked on its work date: issue, then epic, then project. Lines on unlinked work are unassigned.
- **Cost** per month is read as the M17.5 reconciliation reads it: a closed month's frozen lines, an open month's calculated lines. So initiatives and unassigned add up to the reconciliation's total.
  - Adjustments posted for a closed month are not included; they stay in the reconciliation beside it.
  - Figures roll up to programs, portfolios and a total, per month and for the range (up to 36 months).
- **Estimated cost** prices each person's planned hours from allocations (M18.4) at the rate and exchange rate in force on the first of the month. It is reported apart from actual and provisional amounts. Planned hours without a rate are counted as unpriced.
- **Budget versus actual** covers each budget overlapping the range, over the budget's whole period: hours used, and amount left after actual and provisional cost. `covered` is false when the period could not all be read within the 36-month limit.
- **Withholding** applies to everyone without `costs:read`:
  - Any money figure drawn from one or two people is withheld: actual, provisional, CapEx, OpEx, estimated and budget remaining.
  - So is any figure that, less the shown figures inside it, would show the money of one or two people. This is checked along the plan (largest shown places inside it) and, for a range total, along its months.
  - Months of a budget period outside the range count as withheld parts of the budget.
  - Hours are always shown.
  - Finance sees every figure, the number of people and the line keys behind it.
- **Audited:** `plan_budget.set`, and every view as `portfolio.costs_viewed` (range, and whether finance).
- **The Portfolio costs page** (Planning, `portfolio:costs`) shows the report and budgets. Finance can set budgets there.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/portfolio/costs?since=&until=` | `portfolio:costs` | Months of the range; withheld figures are null with `withheld` set; finance also gets people and line keys. 422 `range` |
| `GET /api/v1/portfolio/items/{id}/budgets` | `portfolio:costs` | Every version |
| `POST /api/v1/portfolio/items/{id}/budgets` | `budgets:manage` | `start_month`, `end_month`, `hours`, `amount`, `reason` (needed for a new version). 422 `level`, `budget`, `reason`, `range`; 409 `overlap`, `currency` |

## Acceptance (M18.6)

The requirements' portfolio workflow, as an automated test:

1. A manager creates a portfolio, a program and a cross-team initiative with milestones, and links GitLab and GitHub work to it.
2. The initiative depends on another initiative; a risk and an assumption are recorded.
3. Two teams are allocated to it; capacity and over-allocation are shown.
4. Developers on both teams record time on the linked work, and engineering approves it.
5. Finance sets the initiative's budget; costs are calculated (M17).
6. The manager reviews delivery status, approved time, and budget versus actual as aggregates, without seeing anyone's pay. A total from too few people is withheld.
7. The figures agree with the M17 reconciliation, and each traces back to its links, timesheet lines and cost lines.

### As built (M18.6)

`backend/tests/test_portfolio_acceptance.py` runs these steps against the API.

- **Steps 1–3:**
  - Work is linked on a GitLab connection (`acme/web`) and a GitHub one (`octo/api`).
  - A `blocks` dependency on an initiative past its target date is flagged late.
  - Two teams of two are allocated by percent. A developer also allocated to another initiative shows as over-allocated.
- **Steps 4–5:**
  - Four developers record approved time on the linked issues and repositories.
  - Finance sets the reporting currency, rates and a budget.
- **Step 6:** the manager sees:
  - the initiative's status, dependency, risk, milestone and delivery;
  - its four-person cost and budget remaining;
  - planned hours beside the actuals;
  - a one-person initiative's money withheld.
  - No person, rate or line appears anywhere in the manager's view, and the finance endpoints refuse them.
- **Step 7:**
  - Finance's total equals the reconciliation's total in hours and amount.
  - Every reconciliation line is placed on exactly one initiative or unassigned.
  - The initiative's lines include the reconciliation's groups for both linked projects.
  - Each step is audited.

M18 is done.
