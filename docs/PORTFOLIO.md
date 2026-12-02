# Portfolio planning

Roadmap M18. Decided in [ADR-0021](architecture/ADR-0021-portfolio-planning.md).

M16 gave Baluarte approved time per person ([TIME_CAPTURE.md](TIME_CAPTURE.md)), and M17 priced it ([LABOR_COST.md](LABOR_COST.md)). M18 adds plans to that time. Managers group provider work into initiatives under programs and portfolios, and track milestones, dependencies, risks and delivery. Initiatives are staffed from teams with dated capacity, and finance sets their budgets. Each initiative then shows the approved time, budget and labor cost behind it.

Provider data is read, never written. GitLab and GitHub remain the systems of record for the work itself. Baluarte holds the plans and links them to that work, and it reads delivery status from the providers. Estimates are kept apart from observed data. A plan never becomes an actual, and a link never moves time between initiatives without a record.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M18.1 | Planning structure: portfolios, programs and initiatives (fixed levels), milestones, owners, priorities, target dates and product labels; `portfolio:read` and `portfolio:manage` (migration `0063`) | Planned |
| M18.2 | Links to provider work: GitLab and GitHub projects, epics, issues and merge or pull requests linked to initiatives and milestones, one initiative per work item; delivery status read from the providers (migration `0064`) | Planned |
| M18.3 | Dependencies, risks and assumptions: between initiatives and milestones, with cycle checks, owners and status; delivery status per initiative (migration `0065`) | Planned |
| M18.4 | Teams, capacity and allocations: teams as dated sets of people; capacity from calendars and leave; allocations per person or team, initiative and month, with over-allocation shown (migration `0066`) | Planned |
| M18.5 | Time, budgets and cost: approved time attributed to initiatives through their links; versioned initiative budgets set by finance; estimated cost from allocations; budget versus actual; cost aggregates for managers (migration `0067`) | Planned |
| M18.6 | Acceptance: the requirements' portfolio workflow end to end | Planned |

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

## Dependencies, risks and assumptions (M18.3)

- **Dependencies** between initiatives or milestones, typed `blocks` or `relates`. A `blocks` cycle is refused. A dependency on work not yet done past its due date is flagged.
- **Risks:** a title, owner, likelihood and impact (low, medium or high), mitigation, state (`open`, `mitigated`, `accepted` or `closed`) and a review date. Accepting a risk needs a reason.
- **Assumptions:** stated per initiative, with an owner and a check-by date, and marked held or broken.
- **Delivery status per initiative:**
  - a manager's own status (`on_track`, `at_risk` or `off_track`) with a note;
  - shown beside what the providers report and the milestones' dates;
  - never computed into a single score.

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

## Acceptance (M18.6)

The requirements' portfolio workflow, as an automated test:

1. A manager creates a portfolio, a program and a cross-team initiative with milestones, and links GitLab and GitHub work to it.
2. The initiative depends on another initiative; a risk and an assumption are recorded.
3. Two teams are allocated to it; capacity and over-allocation are shown.
4. Developers on both teams record time on the linked work, and engineering approves it.
5. Finance sets the initiative's budget; costs are calculated (M17).
6. The manager reviews delivery status, approved time, and budget versus actual as aggregates, without seeing anyone's pay. A total from too few people is withheld.
7. The figures agree with the M17 reconciliation, and each traces back to its links, timesheet lines and cost lines.
