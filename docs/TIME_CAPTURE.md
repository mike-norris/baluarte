# Time capture and engineering approval

Roadmap M16. Decided in [ADR-0019](architecture/ADR-0019-time-capture.md).

Baluarte reads the time people log in GitLab ([TIME_TRACKING.md](TIME_TRACKING.md)) but keeps no record of its own: no time outside issues, no timers, and no submission or approval. M16 adds native time beside the imported time, timesheets that a person submits and their approver approves, and a view of missing submissions and unallocated time against work schedules, leave and holidays. M17 (CapEx/OpEx and labor cost, [LABOR_COST.md](LABOR_COST.md)) prices only approved time, so this is its foundation.

Time is effort data and personal data. It is never mapped to a control, never judged by a rule, and never inferred from commits, merge requests or other activity: a person records it, or it is not there.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M16.1 | People: person records that link a Baluarte user to provider usernames, confirmed by an administrator; each person's time zone, source of record for issue time (with an effective date), and time approver with an optional backup (migration `0055`) | Done |
| M16.2 | Calendars: the timesheet period (weekly from a chosen weekday, or monthly) for the whole deployment; work schedules; holidays; leave types (migration `0056`) | Done |
| M16.3 | Native time: manual entries and timers, on an issue, an epic, a project or work outside them (meetings, support, training, administration, leave), with work categories (migration `0057`) | Done |
| M16.4 | Timesheets: a person's period of counted time, submitted, approved or rejected by their approver, and corrected after approval as a new version with the approved one kept (migration `0058`) | Done |
| M16.5 | Missing and unallocated time: submissions due and missing, time short of the schedule net of leave and holidays, and time not allocated to work, shown to approvers and managers and notified | Done |
| M16.6 | Acceptance: a developer's week of mixed imported and native time submitted, approved, corrected and still traceable; timesheets in exports | Done |

## People (M16.1)

- **`person`**: someone whose time is recorded. It may be linked to one Baluarte user (`app_user`) or none: people who never sign in can still be listed, their imported time reported, but they cannot submit.
- **Provider links** (`person_identity`): a provider connection and a username on it. An imported time log belongs to the person whose confirmed link matches its connection and username; until a link is confirmed, the log is **unattributed** and counts for nobody.
- **Suggestions, not automation.** When a user signs in through the same GitLab instance a connection reads, and the username matches, the link is offered to an administrator to confirm. Nothing is linked silently.
- **Time zone** (IANA name, default the deployment's): work dates, timers splitting at midnight and the period boundaries are all in the person's zone.
- **Source of record for issue time**, from an effective date:
  - `provider`: imported logs count; native entries on issues are refused, so the same work is never counted twice. Work outside issues is entered in Baluarte.
  - `baluarte`: native entries count; imported logs are shown beside them but not counted.
  - A change takes effect from a date, never backwards across an approved timesheet.
- **Time approver**: normally the person's manager, with an optional backup, assigned by an administrator, each with a history (`assigned_at`, `ended_at`). Approvers, managers and administrators may approve their own timesheet, recorded as `self` ([time for others](#time-for-others)); others never do.
- Administrators manage people (`settings:manage`); a person sees their own record. Audited as `person.*`.

As built (M16.1):

- **Tables** (migration `0055`): `person`, `person_identity`, `person_source` and `person_approver` ([DATA_MODEL.md](DATA_MODEL.md)), and `app_user.username`, the sign-in's `preferred_username` (or `nickname`) kept current at each sign-in.
- **What the database enforces:**
  - People are never deleted, only deactivated.
  - Links and approver assignments are ended, never rewritten or deleted.
  - Sources are append-only.
  - There is one open link per connection and username (in any case), and one open assignment per person and role.
- **Deployment-wide:** people are managed by administrators acting in the default workspace (`settings:manage`), like other deployment settings. A link may be to any connection, in any workspace.
- **Suggestions** (`GET /people/suggestions`):
  - Signed-in users with no person, whose sign-in issuer has the same host as a connection and who have a username not yet linked there.
  - Usernames with imported time that no open link claims, with their entries and hours.
  - Adding one creates the person and the link; nothing is linked by suggesting it.
- **Source of record:** with no source set, a person's issue time comes from the provider, as it did before M16. Two sources set for the same date: the later one wins. A date inside an approved timesheet is refused from M16.4.
- **Approvers:**
  - Assigning a new approver in a role ends the previous one.
  - The person's own user is refused (`own_approver`), as is the same user as primary and backup (`same_approver`).
  - Linking a person to a user who already approves them is refused too.
- **The People page** (Admin, **People**): suggestions, each person's links, source history, approvers and details, and adding and deactivating people.
- **Audit:** `person.created`, `.updated`, `.linked`, `.unlinked`, `.source_set`, `.approver_assigned` and `.approver_ended`.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/people?state=active\|all` | `settings:manage` (default workspace) | Each person with their user, links, source today (in their time zone) and history, and approvers |
| `GET /api/v1/people/{id}` | the same | One person |
| `GET /api/v1/people/me` | signed in | The caller's own person (or null) and the IDs of the people they approve time for |
| `GET /api/v1/people/suggestions` | `settings:manage` | `sign_ins` and `unattributed`, at most 500 each |
| `POST /api/v1/people` | `settings:manage` + CSRF | `display_name`, `time_zone` (IANA, default `UTC`), `user_id` (optional). 409 `unknown_user` or `user_taken`; 422 `time_zone` |
| `PATCH /api/v1/people/{id}` | `settings:manage` + CSRF | Any of `display_name`, `time_zone`, `user_id` (null to unlink) and `active` |
| `POST /api/v1/people/{id}/identities` | `settings:manage` + CSRF | `connection_id`, `username` (a leading `@` is dropped). 409 `linked_elsewhere`, `already_linked` or `unknown_connection` |
| `POST /api/v1/people/{id}/identities/{identity_id}/end` | `settings:manage` + CSRF | 409 `already_ended` |
| `POST /api/v1/people/{id}/sources` | `settings:manage` + CSRF | `source` (`provider` or `baluarte`), `effective_from`, `reason` (optional, up to 1,000 characters) |
| `POST /api/v1/people/{id}/approvers` | `settings:manage` + CSRF | `user_id`, `role` (`primary` or `backup`). 409 `own_approver`, `same_approver` or `unknown_user` |
| `POST /api/v1/people/{id}/approvers/{approver_id}/end` | `settings:manage` + CSRF | 409 `already_ended` |

## Calendars (M16.2)

- **The timesheet period** is set for the whole deployment, applying to every workspace: `weekly` (with the weekday it starts on, default Monday) or `monthly` (calendar months). Changing it takes effect from the next period boundary after every open timesheet; past timesheets keep the period they were submitted for.
- **Work schedules**: expected minutes per weekday (default 8 hours Monday to Friday), assigned to people with effective dates.
- **Holidays**: dated days off in a named calendar, kept by administrators and assigned to people (a calendar per country or office).
- **Leave types**: vacation, sick, unpaid and others an administrator adds. Leave is time the person records (M16.3) and is approved with their timesheet; it never counts as work.

### As built (M16.2)

- **The period's history is kept** in `time_period`, append-only. Weekly from Monday applies until an administrator chooses otherwise. A change takes effect on the first day of a period of the new kind, after the current period ends, so no period already begun changes. Because timesheets do not exist until M16.4, "after every open timesheet" is enforced as "after the current period".
- **A period never crosses a change.** The period before a change ends the day before it, and the first period after it starts on the change's date. For example, moving from weeks starting Monday to months on Friday 1 January ends the last week of December on Thursday 31 December.
- **Work schedules never change** once made, apart from being archived. An archived schedule cannot be assigned, but people already following it keep it. A person follows a schedule from a date (`person_schedule`, append-only); **a person with no schedule has no expected time**.
- **Holiday calendars** hold dated holidays, at most one per calendar and day. A holiday is removed by ending it (kept, with who removed it), never deleted. A person follows a calendar, or none, from a date (`person_calendar`, append-only).
- **Expected time** for a day is the minutes the person's schedule gives that weekday, or zero on a holiday of the calendar they follow that day. Leave recorded against it counts toward it in M16.5.
- **Leave types** are seeded with `vacation`, `sick` and `unpaid`. A key never changes; the name, whether it is paid and whether it is archived can.
- **Who sees what:** anyone signed in reads the period and leave types, since they record time against them. Administrators of the deployment change everything and read schedules and calendars. Each change is audited as `time_calendar.*`, or `person.schedule_set` and `person.calendar_set`.
- **The UI** is a Calendars page under Admin. On the People page, each person's panel has a Schedule and holidays section.

| Endpoint | Who | Notes |
|---|---|---|
| `GET /api/v1/calendars/period?on=` | signed in | The setting in force, the period holding `on` (default today) and the next, and the history |
| `POST /api/v1/calendars/period` | `settings:manage` + CSRF | `kind`, `week_starts_on` (1 Monday to 7 Sunday, weekly only), `effective_from`, `reason`. 422 `effective_from` (not the first day of a period) or `week_starts_on`; 409 `too_soon` (inside the current period) |
| `GET /api/v1/calendars/schedules?archived=` | `settings:manage` | Schedules with minutes Monday to Sunday |
| `POST /api/v1/calendars/schedules` | `settings:manage` + CSRF | `name`, `minutes` (seven values, 0 to 1,440) |
| `POST /api/v1/calendars/schedules/{id}/archive` | `settings:manage` + CSRF | 409 `archived` |
| `GET /api/v1/calendars/holidays?archived=` | `settings:manage` | Calendars with their holidays |
| `POST /api/v1/calendars/holidays`, `PATCH /api/v1/calendars/holidays/{id}` | `settings:manage` + CSRF | `name`; on PATCH, `archived` too |
| `POST /api/v1/calendars/holidays/{id}/days` | `settings:manage` + CSRF | `day`, `name`. 409 `taken` |
| `POST /api/v1/calendars/holidays/{id}/days/{holiday_id}/remove` | `settings:manage` + CSRF | 409 `already_removed` |
| `GET /api/v1/calendars/leave-types?archived=` | signed in | |
| `POST /api/v1/calendars/leave-types`, `PATCH /api/v1/calendars/leave-types/{key}` | `settings:manage` + CSRF | `key` (lower-case, up to 40), `name`, `paid`; on PATCH, `archived` too. 409 `key_taken`; 422 `key` |
| `POST /api/v1/people/{id}/schedules` | `settings:manage` + CSRF | `schedule_id`, `effective_from`. 409 `archived` or `unknown_schedule` |
| `POST /api/v1/people/{id}/calendars` | `settings:manage` + CSRF | `calendar_id` (null for none), `effective_from`. 409 `archived` or `unknown_calendar` |
| `GET /api/v1/people/{id}/expected?start=&end=`, `GET /api/v1/people/me/expected` | the person, their approvers and administrators; signed in for `me` | Expected minutes per day, the current period by default; at most three years |

## Native time (M16.3)

- **`time_record`** (native): person, work date (in their zone), minutes, work category, what it is for (an issue, merge request, epic or project from the inventory, or nothing for work outside them), description, source `manual` or `timer`, and the timesheet it belongs to.
- **Work categories**: development, review, meeting, support, training, administration and leave, plus categories an administrator adds. A category says whether it needs a work item.
- **Timers**: one running timer per person; starting another stops the first. Stopping a timer that ran past local midnight writes one entry per day. A timer left running more than a day is stopped at the end of its first day and flagged.
- **Rules**:
  - Durations are kept to the minute.
  - Rounding (off by default, or to 5, 6, 10, 15 or 30 minutes) is applied only when a timesheet is submitted, and shown.
  - Entries for an approved or submitted period are refused; corrections go through M16.4.
- **Imported time** stays as collected ([TIME_TRACKING.md](TIME_TRACKING.md)). It is attributed through the person's links and counted or not by their source of record. Removing it in GitLab after approval is shown as a difference, never applied silently (M16.4).

### As built (M16.3)

- **Who records:** a signed-in user records their own time once an administrator has made them an active person. Their approvers, and administrators of the deployment, read it (`?person_id=`) and may record, change and remove entries on their behalf ([time for others](#time-for-others)).
- **Work categories** are seeded with development and review (both need a work item), meeting, support, training, administration and leave. Administrators add, rename and archive them on the Calendars page. A key never changes, and leave never has a work item.
- **Work items** are written as GitLab references and resolved against the inventory, case-insensitively: `group/project`, `group/project#12` (an issue), `group/project!3` (a merge request) or `group&5` (an epic). The project or group must be in the inventory; the issue number is not checked. A path on more than one connection needs `connection_id`. An issue's title is shown when the register has it. Forms find them by title with the work item search (M21.3, [Forms and actions](FORMS_AND_ACTIONS.md#as-built-m213)); a reference typed in full still works.
- **Work items, not projects** (M29.3, [ADR-0032](architecture/ADR-0032-classification-from-labels.md)): a new entry or timer names an epic, a story, an issue, a task or a merge request, never a project alone, whatever its category; it is refused with 422 `project_not_item`. Entries made on a project before M29.3 stay as they are: they can still change, keeping their project, but cannot move to another project or back to one. The entry form, the period grid and the timer offer epics, issues (shown with their GitLab type, such as Story or Task) and merge requests.
- **Entries** are kept to the minute, at most 24 hours per person and day. Work can be dated up to today, and leave (the `leave` category with a leave type) up to a year ahead. An entry is changed while open and removed by marking it, never deleted (trigger). Locking submitted and approved periods comes with timesheets (M16.4).
- **No double counting:** an issue or merge request entry, or timer, is refused (`provider_source`) on a day the person's issue time comes from the provider. Time on a project, an epic or nothing is always recorded in Baluarte.
- **Timers** are not used for leave.
  - Stopping a timer writes an entry per local day, rounded to the minute; a day that rounds to nothing is left out.
  - A timer stopped after running more than a day ends at the end of its first local day instead, and its entry is flagged.
  - The same expiry happens whenever the person reads their time or timer, or starts another timer. So the result never depends on when anyone looks, and no background job is needed.
  - Discarding a timer records nothing.
  - A stopped timer never changes (trigger).
- **Audit:** `time_record.created`, `.updated` and `.removed`; `time_timer.started`, `.stopped`, `.replaced`, `.expired` and `.discarded`; and `time_calendar.category_*`.
- **The UI** is a My time page under Overview: the timer, the period's entries day by day against expected time with previous and next periods, and an Add time form that accepts `1:30`, `90`, `1.5h` or `45m`.

| Endpoint | Who | Notes |
|---|---|---|
| `GET /api/v1/time-capture/categories?archived=` | signed in | |
| `POST /api/v1/time-capture/categories`, `PATCH .../categories/{key}` | `settings:manage` + CSRF | `key`, `name`, `needs_work_item`; on PATCH, `archived` too. 409 `key_taken` or `leave_has_no_item` |
| `GET /api/v1/time-capture/records?person_id=&start=&end=` | signed in: own; another's for their approvers and administrators | The current period by default; `minutes` totals the range |
| `POST /api/v1/time-capture/records`, `PUT .../records/{id}` | the person, their approvers and administrators (`?person_id=`) + CSRF | `work_date`, `minutes`, `category`, `leave_type`, `reference`, `connection_id`, `description`. 422 `needs_work_item`, `project_not_item`, `leave_type`, `future`, `day_full`, `reference`; 409 `provider_source`, `unknown_item`, `ambiguous`, `archived`, `no_person` |
| `POST /api/v1/time-capture/records/{id}/remove` | the same | |
| `GET /api/v1/time-capture/timer` | the person | The running timer, and any entries written by expiring it |
| `POST /api/v1/time-capture/timer/start` | the person + CSRF | `category`, `reference`, `connection_id`, `description`; returns the replaced timer's entries. 422 `leave_timer`, `project_not_item` |
| `POST /api/v1/time-capture/timer/stop`, `.../timer/discard` | the person + CSRF | 409 `no_timer` |

## Timesheets (M16.4)

- **`timesheet`**: one per person and period, holding the counted entries, native and imported, as they stand.
- **States**: `open`, then `submitted`, then `approved` or `rejected`. A rejected timesheet goes back to `open`, with the approver's reason.
- **Submitting** fixes the entries:
  - Each counted entry is copied into `timesheet_line`, with its digest and the rounding applied.
  - An imported log is copied as GitLab reported it at submission.
- **Approving** is the assigned approver's (or backup's) decision. An administrator may step in, and that is audited. Approvers, managers and administrators may approve their own ([time for others](#time-for-others)).
- **Corrections after approval**:
  - The person opens a correction: a new version of the timesheet with a reason.
  - It is submitted and approved again.
  - The approved version is kept, marked superseded, with the differences between the two listed.
  - The database refuses changes to submitted and approved versions.
  - A log changed or removed in GitLab after approval is listed as a difference to correct; it is never applied silently.
- **Audit**: `timesheet.*` with the version and digests.

### As built (M16.4)

- **Versions:** a timesheet is versions of one person's period: `open`, `submitted`, `approved`, `rejected` or `superseded`.
  - At most one version per person and period is open or submitted, and at most one is approved.
  - The database allows only these transitions: open to submitted, submitted to approved or rejected, approved to superseded. Only the state and its decision fields change, and nothing is deleted.
- **Submitting:**
  - Allowed from the period's last day, in the person's time zone. Before anything is submitted, the timesheet shows the entries as they stand, with the rounding that submitting would apply.
  - Copies each counted entry into `timesheet_line` with its rounded minutes and a SHA-256 digest. The version keeps the rounding, the rounded total and a digest over the person, period, version, rounding and line digests.
  - Lines are added only while a version is open, and never change (trigger).
  - Counted entries are the person's entries in the period, plus GitLab time logs under their open links, dated in their time zone, on days their issue time comes from the provider. A negative GitLab log (time removed) is kept as it is.
- **Rounding:** `timesheet_round_minutes` in the time tracking settings (Settings, Time tracking) is off by default, or 5, 6, 10, 15 or 30. Each line is rounded to the nearest unit, halves up, and a line never rounds to nothing. A settings update now keeps any field it does not send.
- **Locking:** while the latest version of a period is submitted or approved, entries on its days are refused (`period_locked`), as are changes and removals. Stopping a timer into such a day is refused too. A timer that is replaced or expires leaves those days out, and the audit event lists them.
- **Deciding:**
  - The person's primary approver or backup decides, in the role they hold. Otherwise an administrator of the deployment may, recorded as `administrator`. Only approvers, managers and administrators decide their own timesheet, recorded as `self`; anyone else gets 403 `not_your_decision`.
  - Rejecting needs a reason. The rejected version is kept, and a new open version follows it, still a correction if the rejected one was.
- **Corrections:** the person opens a correction of their approved version with a reason. That reopens the period. Approving the correction marks the old version `superseded`.
- **Differences:**
  - For an approved version, any difference between its lines and the entries as they now stand is listed, such as a GitLab log changed or removed. It is never applied.
  - For a correction, the differences from the version it corrects are listed. Entries are matched by source: the time record or the GitLab time entry.
- **Decisions:** every submission, approval, rejection and correction is kept in `timesheet_decision` (append-only), and audited as `timesheet.*` with the version, digest and role.
- **The UI:**
  - My time shows the period's timesheet, with Submit, Open a correction, the differences and the history.
  - A Timesheets page under Overview lists the timesheets waiting for the signed-in user and lets them approve or reject.

| Endpoint | Who | Notes |
|---|---|---|
| `GET /api/v1/time-capture/timesheets?person_id=&on=` | the person, their approvers and administrators | The period holding `on` (default today): every version, the current lines (fixed, or as they stand), totals, expected minutes, differences, decisions and what the caller may do |
| `GET /api/v1/time-capture/timesheets/queue` | signed in | Submitted timesheets the caller may decide; every one for an administrator; their own for approvers, managers and administrators. `changed_by` names others who changed the entries |
| `POST /api/v1/time-capture/timesheets/submit` | the person, their approvers and administrators (`?person_id=`) + CSRF | `on`. 409 `too_early`, `already_submitted` or `approved` |
| `POST /api/v1/time-capture/timesheets/{id}/approve` | approver, backup or administrator + CSRF | `reason` (optional). 403 `not_your_decision`; 409 `not_submitted` |
| `POST /api/v1/time-capture/timesheets/{id}/reject` | the same | `reason` (required, 422 `reason`); a new open version follows |
| `POST /api/v1/time-capture/timesheets/{id}/correct` | the person, their approvers and administrators + CSRF | `reason` (required). 409 `not_approved` |

## Time for others

Decided 2026-12-21, changing M16.3 and M16.4.

- **Recording for someone:** a person's approver (primary or backup) and administrators of the deployment review, add, change and remove the person's entries, and submit or open a correction of their timesheet, with `?person_id=`. The usual rules apply: a locked period stays locked, so a submitted timesheet is rejected before it is changed.
- **Who changed what:** each entry gives `changed_by`, the name of whoever last entered or changed it when that was not the person. A timesheet, and its queue item, list in `changed_by` everyone other than the person who entered, changed or removed entries in the period. The person sees both in My time.
- **Approving time you changed:** allowed. The approval is recorded with `changed_by_decider` (migration `0083`), shown as "who also changed entries" and audited.
- **Deciding your own timesheet:** administrators, holders of the manager role and anyone who approves someone's time may approve or reject their own, recorded as `self` and audited. It waits in their own queue, marked *Your own* (`own` in `GET /api/v1/time-capture/timesheets/queue`), and *Approve all on time* leaves it out, so approving your own always takes its own click. Everyone else still cannot.
- **The UI:** on **Timesheets**, a person's name in the team grid and **Open their time** in a review open their time at `/timesheets/people/{id}`: the period, its entries with who changed them, the week grid, Add entry and the timesheet to submit. There is no timer there.

## Missing and unallocated time (M16.5)

- **Missing submissions**: periods ended without a submitted timesheet, per person, for people with a schedule.
- **Short of schedule**: expected minutes (schedule less holidays and approved leave) against the minutes recorded.
- **Unallocated**: time with no work item where its category needs one, and imported time not attributed to any person.
- **Where it shows**: on the approver's queue, in the manager space within the manager's scope, and as a daily notification (missing submissions, to the channels and each person and approver).

### As built (M16.5)

- **Computed, not stored** (`timecapture/missing.py`); migration `0059` only allows the new notification event.
- **Periods**: every period ended (before today in the person's time zone) since the look-back date, for each active person with expected time or recorded time in it. For each: expected minutes (schedule less holidays), leave and worked minutes, `short_minutes` (expected less leave and work, never below zero), and the latest timesheet version's state. Minutes come from the submitted version's lines when there is one, else from the entries and GitLab logs as they stand.
- **Missing**: expected time in the period, nothing submitted or approved, and the grace days (notification setting `grace_days`, default 2) since the period ended have passed.
- **Unallocated**: entries in a category that needs a work item but have none (a category can start needing one after the entry was made), and GitLab time logs under usernames no person's identity is linked to, grouped by connection and username.
- **Who sees what**: approvers and backups see the people they approve; administrators see every active person, and only they see unattributed GitLab logs. The approver's queue is where it shows: the **Timesheets** page lists it under the queue. Managers who approve their people see it there; the manager space itself is not scoped by person yet, so it gains nothing here.
- **Notification** `timesheets_missing` (daily from 08:00 UTC, [NOTIFICATIONS.md](NOTIFICATIONS.md)): the channels get missing timesheets counted by period, without names; with `notify_people` (default on) and the email channel, each person and their current approvers are emailed once per missing timesheet (`timesheet-missing:<person>:<period start>:user:<user>`). Periods of the last 90 days are looked at.

| Endpoint | Who | Notes |
|---|---|---|
| `GET /api/v1/time-capture/timesheets/missing` | signed in | `since` (default 90 days ago, at most 366; 422 `since`), `person_id`. Periods, unallocated entries and, for administrators, unattributed GitLab logs |

## Fix in GitLab (M29.4)

Decided in [ADR-0032](architecture/ADR-0032-classification-from-labels.md). For people whose issue time comes from GitLab, Baluarte lists what to change there and never writes it. The person makes the change in GitLab and says so with *Done in GitLab*; Baluarte collects the projects concerned again at once, and the item is *Checking* until a collection that read them settles it.

### As built (M29.4a)

- **What is listed** (`timecapture/gitlab_fixes.py`), for days whose issue time comes from GitLab:
  - **Missing time**: each period ended in the last 35 days, not submitted or approved, that is short of the schedule (as in [missing time](#as-built-m165)), with its short days. Computed, not stored.
  - **Corrections**: what an approver asks GitLab to show for the person on an issue or merge request on a day (0 to remove it), with a note. Stored (`gitlab_time_correction`) until a collection shows exactly that, rounded to the minute, or the approver withdraws it.
  - **Labels**: with a label map in force, each issue or merge request in the open months (at most 90 days back) whose time no mapped label classifies: no finance label on it or its epic, an epic Baluarte cannot read, no epic, or conflicting labels (the label sources of [LABOR_COST.md](LABOR_COST.md)). Labels not read yet are not listed. Computed, not stored.
- **Done in GitLab**: only the person marks an item done; Baluarte never acts in GitLab for anyone, approvers included. It stores a check (`gitlab_fix_check`) per connection and queues a time collection of just the projects concerned: the item's project, or for missing time every project the person logged on in the last 90 days. Each is re-read from the day before the item's first day (within the project's collected history), and the issue contexts and the epics above them are read again so new labels show. The collection is recorded as a `time_check` run, which the freshness of full time collections does not count.
- **Checking, confirmed, reopened**: after every time collection, full or on request, Baluarte settles what it read. A correction GitLab now shows is confirmed. A check marked before the run started, whose projects the run read back to the check's first day (a scheduled collection re-reads only recent days, so an older period is settled by its own check), is confirmed when the item is gone from the list and reopened otherwise; a reopened item can be marked done again. A change made in GitLab without *Done* is confirmed by the next collection all the same. Only what a collection reads feeds timesheets, classification and cost.
- **A submitted period** no longer lists missing time; correcting it then takes a timesheet correction, as before.

| Endpoint | Who | Notes |
|---|---|---|
| `GET /api/v1/time-capture/gitlab-fixes` | the person, their approvers and administrators (`?person_id=`) | Corrections, then missing time, then labels. Each item: `key`, `kind` (`missing_time`, `correction`, `label`), `title`, `state` (`open`, `checking`, `reopened`), `reference` and `url` in GitLab, dates, `minutes`, `shown_minutes`, `short_days`, `labels`, `reason`, `note`, `requested_by`; `own` says whether the caller may mark items done |
| `POST /api/v1/time-capture/gitlab-fixes/done` | the person + CSRF | `key`. 404 not on the list; 409 `checking`, `nothing_to_collect`, `no_person` |
| `GET /api/v1/time-capture/gitlab-fixes/team` | signed in | The people the caller approves who have items, counted by state and kind |
| `POST /api/v1/time-capture/gitlab-corrections?person_id=` | their approvers and administrators + CSRF | `reference` (an issue or merge request), `connection_id`, `work_date`, `minutes` (0–1440), `note`. 422 `not_an_item`, `future`, `minutes`, `note`; 409 `not_provider` (that day's issue time is recorded in Baluarte), `unknown_item` |
| `POST /api/v1/time-capture/gitlab-corrections/{id}/withdraw?person_id=` | their approvers and administrators + CSRF | 409 `settled` once withdrawn or confirmed |

### As built (M29.4b)

- **My time** shows **Fix in GitLab** first when the person has anything to change: each item with what GitLab shows and should show, the approver's note, *Open in GitLab ↗*, *Done in GitLab*, and *Checking* or *Not confirmed*. A person with nothing to fix sees nothing.
- **Their time** (`/timesheets/people/:id`, for approvers and administrators) shows the same list without *Done in GitLab*, *Withdraw* on corrections, and **Ask for a correction in GitLab**: the issue or merge request, the day, what GitLab should show (or *Remove the time*), and why.
- **Timesheets** lists **Still to fix in GitLab**: the people one approves with items open, counted by kind, and how many are being checked.
- **Inbox**: each item not being checked is a task (`gitlab_fix`) linking to My time ([FORMS_AND_ACTIONS.md](FORMS_AND_ACTIONS.md#waiting-for-you-m211)).

## Acceptance (M16.6)

- An automated end-to-end test of one developer's week:
  - The week mixes GitLab-imported time and native entries, including a timer across midnight and a meeting outside issues.
  - The developer submits it, their approver approves it, the developer corrects it, and it is approved again.
  - The first approved version stays readable, with the differences listed.
- Timesheets join the time-per-person export: the version, state, approver and line digests, under the same access as time per person.

### As built (M16.6)

- **Acceptance test** (`tests/test_time_capture_acceptance.py`): a week of GitLab logs collected from a fake GitLab (an issue, a merge request, and another person's log that is not counted), a meeting outside issues, a timer from 23:30 to 01:15 split across midnight, and support time. Issue time recorded in Baluarte on a GitLab-sourced day is refused. The developer submits, the approver approves, the developer corrects Friday from support to training and it is approved again. Version 1 stays readable as submitted with its digest, and the approved correction lists what it changed. The export holds both versions, the verifier passes, and a changed line is caught.
- **Earlier versions**: `GET /api/v1/time-capture/timesheets?version=N` lists that version's lines as submitted (`shown`); 404 `no_version`. `corrections` lists what a correction changed in the version it corrects, in any state after submission, so an approved correction stays explained. The timesheet panel shows **Earlier versions** and **What this correction changed**.
- **Export** (evidence export with `include_people`, format v6, manifest v8): `timesheets` (every version past open whose period overlaps `since`/`until`: state, `corrects_id`, rounding, minutes, digest, `decided_by` as `user:<id>`, `decided_as`, reasons) and `timesheet_lines` (JSON lines in a ZIP: every field the line digest covers, and the digest). Administrators export everyone's; a manager exports the timesheets of the people they approve or back up, whole (decided 2026-12-01), and `time_people.timesheet_people` says which. `baluarte-verify-export` recomputes each line digest and each timesheet digest from its lines in order. A line whose text was redacted on export no longer matches its digest; the manifest says so.
