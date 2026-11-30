# Time capture and engineering approval

Roadmap M16. Decided in [ADR-0019](architecture/ADR-0019-time-capture.md).

Baluarte reads the time people log in GitLab ([TIME_TRACKING.md](TIME_TRACKING.md)) but keeps no record of its own: no time outside issues, no timers, and no submission or approval. M16 adds native time beside the imported time, timesheets that a person submits and their approver approves, and a view of missing submissions and unallocated time against work schedules, leave and holidays. M17 (CapEx/OpEx and labor cost) prices only approved time, so this is its foundation.

Time is effort data and personal data. It is never mapped to a control, never judged by a rule, and never inferred from commits, merge requests or other activity: a person records it, or it is not there.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M16.1 | People: person records that link a Baluarte user to provider usernames, confirmed by an administrator; each person's time zone, source of record for issue time (with an effective date), and time approver with an optional backup | Planned |
| M16.2 | Calendars: the timesheet period (weekly from a chosen weekday, or monthly) for the whole deployment; work schedules; holidays; leave types | Planned |
| M16.3 | Native time: manual entries and timers, on an issue, an epic, a project or work outside them (meetings, support, training, administration, leave), with work categories | Planned |
| M16.4 | Timesheets: a person's period of counted time, submitted, approved or rejected by their approver, and corrected after approval as a new version with the approved one kept | Planned |
| M16.5 | Missing and unallocated time: submissions due and missing, time short of the schedule net of leave and holidays, and time not allocated to work, shown to approvers and managers and notified | Planned |
| M16.6 | Acceptance: a developer's week of mixed imported and native time submitted, approved, corrected and still traceable; timesheets in exports | Planned |

## People (M16.1)

- **`person`**: someone whose time is recorded. It may be linked to one Baluarte user (`app_user`) or none: people who never sign in can still be listed, their imported time reported, but they cannot submit.
- **Provider links** (`person_identity`): a provider connection and a username on it. An imported time log belongs to the person whose confirmed link matches its connection and username; until a link is confirmed, the log is **unattributed** and counts for nobody.
- **Suggestions, not automation.** When a user signs in through the same GitLab instance a connection reads, and the username matches, the link is offered to an administrator to confirm. Nothing is linked silently.
- **Time zone** (IANA name, default the deployment's): work dates, timers splitting at midnight and the period boundaries are all in the person's zone.
- **Source of record for issue time**, from an effective date:
  - `provider`: imported logs count; native entries on issues are refused, so the same work is never counted twice. Work outside issues is entered in Baluarte.
  - `baluarte`: native entries count; imported logs are shown beside them but not counted.
  - A change takes effect from a date, never backwards across an approved timesheet.
- **Time approver**: normally the person's manager, with an optional backup, assigned by an administrator, each with a history (`assigned_at`, `ended_at`). An approver never approves their own timesheet; in development mode they may, recorded as `development_review`, as elsewhere.
- Administrators manage people (`settings:manage`); a person sees their own record. Audited as `person.*`.

## Calendars (M16.2)

- **The timesheet period** is set for the whole deployment, applying to every workspace: `weekly` (with the weekday it starts on, default Monday) or `monthly` (calendar months). Changing it takes effect from the next period boundary after every open timesheet; past timesheets keep the period they were submitted for.
- **Work schedules**: expected minutes per weekday (default 8 hours Monday to Friday), assigned to people with effective dates.
- **Holidays**: dated days off in a named calendar, kept by administrators and assigned to people (a calendar per country or office).
- **Leave types**: vacation, sick, unpaid and others an administrator adds. Leave is time the person records (M16.3) and is approved with their timesheet; it never counts as work.

## Native time (M16.3)

- **`time_record`** (native): person, work date (in their zone), minutes, work category, what it is for (an issue, merge request, epic or project from the inventory, or nothing for work outside them), description, source `manual` or `timer`, and the timesheet it belongs to.
- **Work categories**: development, review, meeting, support, training, administration and leave, plus categories an administrator adds. A category says whether it needs a work item.
- **Timers**: one running timer per person; starting another stops the first. Stopping a timer that ran past local midnight writes one entry per day. A timer left running more than a day is stopped at the end of its first day and flagged.
- **Rules**:
  - Durations are kept to the minute.
  - Rounding (off by default, or to 5, 6, 10, 15 or 30 minutes) is applied only when a timesheet is submitted, and shown.
  - Entries for an approved or submitted period are refused; corrections go through M16.4.
- **Imported time** stays as collected ([TIME_TRACKING.md](TIME_TRACKING.md)). It is attributed through the person's links and counted or not by their source of record. Removing it in GitLab after approval is shown as a difference, never applied silently (M16.4).

## Timesheets (M16.4)

- **`timesheet`**: one per person and period, holding the counted entries, native and imported, as they stand.
- **States**: `open`, then `submitted`, then `approved` or `rejected`. A rejected timesheet goes back to `open`, with the approver's reason.
- **Submitting** fixes the entries:
  - Each counted entry is copied into `timesheet_line`, with its digest and the rounding applied.
  - An imported log is copied as GitLab reported it at submission.
- **Approving** is the assigned approver's (or backup's) decision, never the person's own. An administrator may step in, and that is audited.
- **Corrections after approval**:
  - The person opens a correction: a new version of the timesheet with a reason.
  - It is submitted and approved again.
  - The approved version is kept, marked superseded, with the differences between the two listed.
  - The database refuses changes to submitted and approved versions.
  - A log changed or removed in GitLab after approval is listed as a difference to correct; it is never applied silently.
- **Audit**: `timesheet.*` with the version and digests.

## Missing and unallocated time (M16.5)

- **Missing submissions**: periods ended without a submitted timesheet, per person, for people with a schedule.
- **Short of schedule**: expected minutes (schedule less holidays and approved leave) against the minutes recorded.
- **Unallocated**: time with no work item where its category needs one, and imported time not attributed to any person.
- **Where it shows**: on the approver's queue, in the manager space within the manager's scope, and as a daily notification (missing submissions, to the channels and each person and approver).

## Acceptance (M16.6)

- An automated end-to-end test of one developer's week:
  - The week mixes GitLab-imported time and native entries, including a timer across midnight and a meeting outside issues.
  - The developer submits it, their approver approves it, the developer corrects it, and it is approved again.
  - The first approved version stays readable, with the differences listed.
- Timesheets join the time-per-person export: the version, state, approver and line digests, under the same access as time per person.
