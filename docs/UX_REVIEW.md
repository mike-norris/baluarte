# UX review: from a catalogue of features to a place people work

A walk through every area of the sandbox (`deploy/compose/sandbox.yaml`) as each persona, written
as what a product designer would change. Decided 2026-12-16 as milestone M26
([ADR-0029](architecture/ADR-0029-role-homes-and-areas.md)): role homes, the rotating attention
strip, seven areas with **Team** in place of Time, and links out to the provider wherever
Baluarte cannot finish a task itself.

## What it feels like today

Baluarte is thorough and honest: every number explains itself, every state is named, nothing
is hidden. The cost is that **everything is said at the same volume**. A first-time person meets:

- **Five notices before any content** on the dashboard: the sandbox banner, a red "overdue" bar,
  a "things waiting" card, an inventory caveat and an amber "evaluation stale" box. When
  everything is a warning, nothing is.
- **37 menu items in 11 sections** for an administrator, and 26 for a developer whose only jobs
  are logging time and submitting a timesheet. The Governance page then adds its own tab row
  that repeats Templates and Change sets.
- **Forms before content.** Findings, Inventory, Issue register, Reports, Dashboards, Portfolio
  and My time all open with filters, "Add" forms or settings, and the thing you came to see is
  below the fold.
- **The answer at the bottom.** A finding's one useful sentence ("main needs 1 approval, 2 are
  required; authors can approve their own merge requests") sits under raw JSON; the fix and
  exception buttons are in the side column; the history repeats the same row five times.
- **A snapshot, not a story.** The dashboard has no trend line, no "since last week". Trends
  exist, but in a tab under Manager, behind a form and a *Show* button.
- **Dead ends.** Evidence gaps lists what is missing but offers no button to add evidence or
  start an assessment. Settings says "GitLab is not connected" while Connections lists two.
- **Addresses that don't match names.** `/templates` and `/waiting` are "Page not found"; the
  pages live at `/governance/templates` and `/reviews`.

The good news: the pieces that work are already the right pattern. **Waiting for you** is one
list, each row with one clear action. The rest of the product should feel like that page.

## Principles

1. **One job per page.** Each page answers "what should I do here?" in its first screen.
2. **Content first, controls on demand.** Lists open on the list; filters are chips and saved
   views; create forms open in a drawer from a button.
3. **One loud thing at a time.** An attention budget: at most one red element per screen, and
   it is always the next action.
4. **Every number has a direction.** A count without "up 3 since last week" is half an answer.
5. **Every problem has a next step.** No state that says "missing", "stale" or "not met"
   without a button that starts fixing it.
6. **Say it like a person.** A sentence first, the technical detail behind *Show details*.
7. **Make the right thing a habit.** Weekly rhythms, visible progress and a clear "done" state
   reward people for coming back.

## The big ideas

### 1. A home for each role, not one dashboard for everyone

Sign-in lands on **Home**, built around the person's job. The sandbox personas map neatly:

| Role | Home shows | The one question it answers |
|---|---|---|
| Developer | **My week**: a Mon–Fri time grid with today highlighted, the running timer, "Submit week" when ready | "Is my time in?" |
| Engineering manager | **Team pulse**: approvals waiting, who has not submitted, review rate and open findings for my teams, each with a 12-week sparkline | "Is my team on track?" |
| Security analyst | **Fix queue**: findings ranked by severity × age × deadline, exceptions expiring soon | "What do I fix next?" |
| Auditor | **Audit readiness**: one meter per framework (controls met, evidence fresh, assessments approved), gaps listed with actions | "Are we ready, and what is left?" |
| Finance | **Month close**: this period's status, unapproved classifications, rate gaps, "Close the month" | "Can I close?" |
| Administrator | **System health**: connections, collection age, backups, MFA, setup checklist | "Is Baluarte itself OK?" |
| Administrator as compliance officer (M27.6, the administrator's first home) | **Compliance**: the organization's own controls met and not met, changes still to ask for, requests sent and done | "Are our controls met, and what do I ask for next?" |

People with several roles get tabs across the top of Home, in the order of their roles. The
current posture dashboard becomes **Posture**, one click away, not the front door.

### 2. One attention strip instead of five banners

Replace stacked notices with a single slim strip under the header that shows **one message at a
time**, most urgent first ("1 finding is overdue · Fix it"):

- each message stays **10 seconds**, then the next one shows, in a continual loop;
- **previous** and **next** buttons step through them by hand, with a position ("2 of 5");
- **acknowledge** hides a message for **2 days**; it comes back after that if it is still true,
  or straight away if it gets worse (a new overdue item, a higher severity);
- rotation pauses while the pointer or keyboard focus is on the strip, and when the person has
  asked for reduced motion; the strip is a polite live region so screen readers are not
  interrupted every 10 seconds;
- the action link in each message goes straight to the page that fixes it. Staleness stops being a box on every page and becomes a quiet badge on the data it
affects ("data 13 days old · Refresh"), turning amber only when it matters for the decision on
screen. The sandbox banner shrinks to a corner ribbon.

### 3. Navigation by job: 37 items become 7 areas

Home, Fix, Change, Audit, Plan, **Team** and Admin. Team holds everything about people's time
and the cost of it, which is broader than "Time".

| Area | Holds today's |
|---|---|
| **Home** | role home, Posture (today's Dashboard), Inbox (Waiting for you) |
| **Fix** | Findings, Exceptions, Fixes (Remediation plans), Code changes |
| **Change** | Templates, Change sets, Labels (taxonomy + plans in one page), Baselines |
| **Audit** | Controls, Issue register, Evidence, Assessments, Gaps, Exports, Audit log |
| **Plan** | Portfolio, Costs, Releases |
| **Team** | My time, Timesheets, Issue time plans, Capacity, CapEx/OpEx |
| **Admin** | Connections, Inventory, Workspaces, Accounts, People, Calendars, Settings, Baluarte's own compliance |

Areas a role cannot use disappear rather than showing empty. Inside an area, sub-pages are tabs
at the top (one menu, not two). The sidebar collapses to icons; the **Jump to** box becomes a
⌘K command palette that also runs actions ("Log 2h on api#203", "Request exception", "New change
set"), so experienced people rarely touch the menu.

### 4. No dead ends: finish here, or go where it can be finished

Every state that says "missing", "failing", "stale" or "not met" carries a next step. Baluarte
does not need to hold or change everything itself: when the fix belongs in GitLab or GitHub, the
row links **straight to the provider page where the change is made**, already pointed at the
right project and setting, for example:

| Situation | Link goes to |
|---|---|
| Approvals too few on a GitLab project | the project's *Settings → Merge requests → Approval rules* |
| Default branch unprotected on GitHub | the repository's *Settings → Rules → Rulesets* (or *Branches*) |
| Secret scanning off | the repository's *Settings → Code security* |
| A member with too much access | the group's or organization's *Members* page, filtered to that person |
| Time missing on an issue | the issue itself, to log time there |
| A change without review | the merge request or pull request |

The link says where it goes ("Open in GitLab ↗"), opens in a new tab, and the page reminds the
person that the result shows here after the next collection, with a *Collect now* button.
Baluarte's own fixes and change sets stay the first choice where they exist; the provider link is
the fallback that always exists. Evidence gaps get *Add evidence* and *Start assessment*;
exceptions about to expire get *Renew*; a stale connection gets *Test connection*.

### 5. Lists: content first, saved views make habits

Every list opens on its rows, with:

- a search box and **filter chips** ("Severity: High ×") instead of an eight-field form;
- **saved views** as tabs with live counts ("Mine 3 · Overdue 1 · New this week 4"), shareable
  by link, so a team's Monday review is one click every week;
- row actions inline and bulk actions in a bar that appears when rows are selected;
- an empty state that celebrates ("Nothing overdue. Nice.") rather than apologises.

### 6. Detail pages tell a story

Every record (finding, exception, change set, control, timesheet) uses the same shape:

1. **Headline sentence**: what is wrong or what is being asked, in plain words.
2. **Why it matters**: the controls and frameworks it affects, as chips.
3. **What to do**: one primary button (*Plan a fix*, or *Fix in GitLab ↗* where Baluarte cannot), one secondary (*Request exception*).
4. **Timeline**: a single history with changes collapsed ("Failed 5 times since 3 Dec").
5. **Evidence and technical detail**: collapsed, for the auditor who needs it.

### 7. Every number has a trend

- Stat tiles get a **sparkline and delta** ("15 open findings, ▲3 vs last week").
- Trends load immediately with a sensible default; the date form becomes a "Last 12 weeks"
  chip.
- **"Since your last visit"** on Home: new findings, approvals given, exceptions that expired,
  drift that appeared, as a short list.
- An optional **weekly digest** (notification channel already exists) with the same content.
- Patterns surfaced, not just plotted: "Review rate drops every release week", "3 repos fail the
  same rule; one change set fixes all of them → *Build it*".

### 8. Habits and progress

- **Rhythms**: Home shows the week's routine for the role (Developer: "Submit by Friday";
  Manager: "Approve by Monday"; Security: "Triage new findings"), checked off as done.
- **Progress meters with targets**: "Audit readiness 72 %, target 90 % by 31 Jan", "Timesheets on
  time: 8 weeks running".
- **Close the loop**: after an action, say what changed and what is next ("Exception approved.
  2 findings left on this project → *Next*").

### 9. Setup that guides

A first-run checklist on the administrator's Home: connect a provider → choose a compliance
profile → apply a baseline → invite people → set calendars, each with progress and a link.
It disappears when done and comes back if something breaks (a connection fails, a backup is
late).

## Language

Keep the domain terms but make each one obvious and distinct. Proposed renames:

| Today | Proposed | Why |
|---|---|---|
| Dashboard / Dashboards | Posture / Metrics | Two pages, nearly the same name |
| Waiting for you | Inbox | Shorter, familiar |
| Remediation plans | Fixes | Plain word; matches "Plan a fix" |
| Code changes vs Change sets | Merged changes vs Bulk changes | They are unrelated but sound alike |
| Label taxonomy + Label plans | Labels (tabs: Standard, Plans) | One idea, one place |
| Classifications | CapEx/OpEx | Says what it is |
| Baluarte compliance | Baluarte's own security | Not confused with the product's compliance features |
| "Could not be decided" | "No answer yet" | Friendlier, same meaning |

Also:

- **Times**: relative first ("13 days ago"), exact UTC on hover; the person's own time zone for
  their own time entries.
- **Page subtitles** say what to do, not what the page is ("Fix what fails, or explain why
  not").
- **Addresses match names** (`/templates`, `/inbox`, `/fixes`) as well as the old ones. Links
  keep using the old addresses, because notifications, exports and bookmarks already point at
  them; both keep working.

## Page by page

| Page | Change |
|---|---|
| Sign-in (sandbox) | Each persona card shows "You'll land on: My week" so the role idea is learnt from the start |
| Dashboard | Becomes Posture: trend tiles, "what changed", rule results as one bar instead of a table of definitions |
| Inbox | Keep; add grouping by due date (Overdue, This week, Later) and keyboard approve/next |
| Manager | Splits into Team pulse (Home) and Posture filters; Trends tab content moves into every tile |
| Connections | Health first (green/amber/red with one sentence), technical rows behind *Details* |
| Inventory | List first; collection status as a badge; exclusions as a row action plus a "Scope" tab |
| Templates / Change sets | A change set builds on one page with a live impact preview ("3 repos · 9 changes · 1 left to people") instead of four steps; Escape closes only an open list, never the whole form |
| Labels | Taxonomy and plans in one page; drift shown as a before/after label strip |
| Baselines | Rules grouped by what they protect ("Who can merge", "Who can see"), not by key |
| Findings | Saved views; group by rule with "fix all" when one change set can fix several |
| Finding detail | Story layout (idea 5); identical history rows collapsed |
| Exceptions | Expiry timeline ("4 expire in the next 30 days"); renew in one click |
| Controls | Readiness meter per framework; each control row shows its weakest link and the action |
| Evidence gaps | Every gap gets *Add evidence* or *Start assessment* in the row |
| Findings (any) | *Fix in GitLab ↗* / *Fix in GitHub ↗* deep link next to Baluarte's own fix where one exists |
| Issue register | Issues list first; selection rules on their own tab with plain-language previews |
| Evidence exports / Audit log | "What do you need to show?" wizard (period, framework, sample) with a preview of what will be included |
| Portfolio | Plan first as a timeline (roadmap view) with status colours; *Add* as a button and drawer |
| Capacity | Heat map of people × weeks; over-allocation in one colour |
| My time | Weekly grid you type into; the timer floats in the header across all pages |
| Timesheets | Manager view as a team × week grid with "Approve all on time" |
| CapEx/OpEx | Month-close checklist with progress |
| Reports | Fix the layout (filters squeezed into the right of an empty box); start from report templates ("Hours by initiative this quarter") |
| Metrics (Dashboards) | The four delivery metrics with benchmark bands (elite/high/medium/low) |
| Settings | Remove the legacy "GitLab connection" card that contradicts Connections; group settings by task |
| Help | Context help as a side panel with "Show me" links that highlight the control on the page |

## Bugs noticed on the way

- Settings shows "GitLab is not connected … Connect GitLab" while two connections exist.
- Reports and Dashboards: filters crammed into the right edge of an otherwise empty card.
- `/templates` and `/waiting` are "Page not found".
- New change set: Escape in a picker closes the whole drawer and loses the input.

## Steps

| Step | Delivers | Why first |
|---|---|---|
| UX.1 Quiet and clear | Rotating attention strip (10 s, previous/next, acknowledge for 2 days), staleness badges, renames, addresses with redirects, the four bugs | Biggest relief for least code |
| UX.2 Navigation and homes | Seven areas (Home, Fix, Change, Audit, Plan, Team, Admin), tabs within areas, role homes, ⌘K actions | Fixes "I can't find things" |
| UX.3 No dead ends, lists and details | Provider deep links on every failing state, gaps with actions, chips, saved views with counts, story layout | Fixes "I don't know what to do" |
| UX.4 Trends and habits | Sparklines and deltas, since-last-visit, digest, rhythms, readiness meters | Brings people back |
| UX.5 Signature views | Time grid, timeline portfolio, capacity heat map, one-page change set, setup checklist | The places people spend the most time |
| UX.6 Acceptance | Walk each persona's top tasks, timed and counted in clicks, against today's numbers | Proves it is simpler |

Each step is shippable on its own and keeps the API unchanged except where a page needs a new
summary (deltas, since-last-visit, readiness).

## As built

| Step | Delivered |
|---|---|
| UX.1 | Attention strip (10 s rotation, previous/next, acknowledge for 2 days), data-age badges, clearer names with old addresses redirected, the four bugs above fixed |
| UX.2 | Seven areas with tabs inside each; Home at `/` with six role homes (My week, Team pulse, Fix queue, Audit readiness, Month close, System health); Posture at `/posture`; actions in the jump box, focused with ⌘K |
| UX.3 | "Fix in GitLab ↗" / "Fix in GitHub ↗" on findings and inventory; *Add evidence* and *Start assessment* on every evidence gap; saved views with counts and filter chips on Findings; the finding story card |
| UX.4 | Sparkline and week-on-week change on Posture's pass rate; one fix plan offered when a rule fails in three or more projects; since your last visit on Home; each home's weekly routine; Metrics period presets; readiness meter per framework on Controls |
| UX.5 | Sandbox cards name the landing home; Inbox grouped by when tasks are due; Exceptions expiring in 30 days; capacity heat map; Portfolio timeline; My time grid; the change set on one page with a live project preview; *Approve all on time* for routine timesheets |

| UX.7 | Posture rule results as one bar with a key; *Reassess* straight from an expiring exception; identical evaluations folded in a finding's history; `j`/`k` through list rows; connection health as one sentence with details folded; DORA bands on Metrics; report templates; Settings grouped by task; each control's weakest link and next step; Findings by rule with one fix for all; baseline rules grouped by what they protect; Inventory collection badge, row exclude/include and a Scope tab; Portfolio *Add* in a side panel; month-close checklist; Issue register issues first with rules as sentences; Labels taxonomy and plans as tabs with a before/after label strip; Timesheets team grid; "What do you need to show?" on Evidence; Manager trend tiles; a running timer in the header; page help in a side panel |

| UX.8 | The weekly digest leads with what changed this week (new and fixed findings, the pass rate against a week ago); "Show me" links in help that outline the control on the page; `a` moves to a task's Approve button and `n` opens the next task; the Change area's tabs under headings; renamed pages at their new addresses (`/inbox`, `/fixes`, `/merged-changes`, `/capex-opex`, `/metrics`, `/own-security`), the old ones redirecting |

Nothing from the review is deferred.

## Acceptance (UX.6)

Each persona's top tasks, counted in interactions (a click, a choice from a list or a field
filled) from the page that opens after sign-in to the answer or the finished action. The v0.3.0
numbers are counted from that release's pages (42 sidebar pages, the dashboard as the front
door); the new numbers were walked on the sandbox. Time was not measured: the counts are the
like-for-like measure.

| Persona | Task | v0.3.0 | Now | How |
|---|---|---|---|---|
| Analyst | What do I fix next? Open it | 4 | 1 | Fix queue is the home and ranks overdue, then severity |
| Analyst | Make the fix where the setting lives | 7 | 2 | Finding → *Fix in GitLab ↗* |
| Analyst | One rule failing in many projects | 6 | 2 | Posture offers *Plan one fix for all of them* |
| Manager | Approve last week's three routine timesheets | 7 | 3 | Timesheets → *Approve all on time* → confirm |
| Everyone | Record a five-day week on one work item | 21 | 9 | My time grid: category, work item, five cells, Record |
| Auditor | Could we pass an audit today? | 4 | 0 | Audit readiness is the home; Controls shows a meter |
| Auditor | Close an evidence gap | 6 | 3 | Gap row → *Add evidence* (prefilled) → save |
| Finance | Can we close the month? | 2 | 0 | Month close is the home |
| Admin | Build a change set for one group | 12 | 8 | One page: template, group, title, reason, Submit |
| Admin | Is Baluarte healthy? | 5 | 0 | System health is the home |

Every failing, missing or stale state checked on the sandbox has a next step: a Baluarte action
or a provider link.

