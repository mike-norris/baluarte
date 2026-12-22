# Control reviews

Each of the organization's own controls ([OWN_CONTROLS.md](OWN_CONTROLS.md)) is reviewed by its accountable person on a fixed schedule: they confirm it works, or say it does not ([ADR-0031](architecture/ADR-0031-control-reviews.md), roadmap M28).

## The schedule

- **How often.** From the control's frequency: weekly, monthly, quarterly, semiannual or annual. Continuous controls, decided by rules all the time, are still reviewed quarterly.
- **Periods are fixed.** Weeks run Monday to Sunday and months are calendar months. Quarters, halves (quarters 1 and 2, then 3 and 4) and years follow the fiscal calendar (Settings → Organization; January by default). A review is due by the last day of its period and can be done from its first day.
- **When it starts.** A control is scheduled from the day it first has both an accountable person and a frequency, while it is not retired or not applicable. The first period starts that day, so a control is never due for time before it was scheduled. Time without a person, frequency or scope is skipped.
- **Changes.** A change of frequency applies from the next period; the period running keeps its length. Periods already scheduled keep their reviews.
- **Missed reviews.** A period that ends without a review is **overdue**. It stays due until it is reviewed, and a late review never moves later periods.

A period is **reviewed** by a review of it, or by an assessment of the control approved during it ([control assessments](EVIDENCE_MANAGEMENT.md#control-assessments-m153)); **overdue** once it has ended without one; **due** while it runs; and **upcoming** after today. The schedule lists the latest 12 periods, every overdue one, and the next.

## Reviews

- **Who.** Only the accountable person of the control's version in force. Others see the schedule and the reviews.
- **What.** The period (any that has started, missed ones included), whether the control **works** or **does not work**, a note of up to 2,000 characters (required when it does not work), and up to 20 of the organization's submitted or accepted evidence items. It is recorded with the control's version in force.
- **Never changed.** A trigger refuses changes and deletion. To correct a review, review the period again; the latest review of a control counts.
- **A reported problem.** When the latest review says the control does not work, the control shows "owner reports a problem" with the note, until a later review says it works. It does not change the status its rules give.

Audited as `own_control.reviewed`, with the control, version, period, outcome, the evidence item IDs and whether it was late.

## Reminders

- **Inbox.** The accountable person has one task for each control with a review due or missed, titled with the control and how many reviews were missed, due by the end of its oldest open period. It leads to the control's page and goes once the open periods are reviewed.
- **Compliance home.** The compliance officer's home has a **Control reviews** card: controls whose owner reports a problem, then those with missed reviews, those with no one to ask, and those due now.
- **Notifications** (Settings → Notifications, **Control reviews**, off by default, [NOTIFICATIONS.md](NOTIFICATIONS.md)): once a day from 08:00 UTC, the channels get a count of controls with a missed review and of controls with no one to ask, without names. With **Also email each control's accountable person** (on by default) and the email channel on, the person is emailed once when a review becomes due and once when it becomes overdue, at the address they sign in with; each email is sent once (migration 0087).

## For the compliance officer

**Audit → Control reviews** lists each control that is not retired, most urgent first: those whose owner reports a problem, those with missed reviews, those with no one to ask (a frequency but no accountable person), then those due now. Each row gives the accountable person, what is due or missed, the next due date and the latest review.

## Evidence calendar

**Audit → Evidence calendar** (M28.4) lists, for the next 90 days (30, 180 or 365 on request) and anything overdue, what is due when, by date:

- **Control reviews**: each open period (missed or due) and the next one, linked to the control.
- **Evidence freshness**: accepted evidence whose `valid_until` falls in the window, or passed in the last 90 days without an accepted correction. Restricted items are listed only for evidence reviewers and whoever added them; anyone without `evidence:read` sees none.
- **Met outside Baluarte** and **out of scope**: own controls in force and framework control records (manual and not applicable mapping changes) whose review-by date falls in the window or has passed.
- **Exceptions ending**: approved policy and template exceptions, and, with `compliance:read`, operating profile exceptions.

**Export CSV** downloads the same list (date, overdue, kind, item, detail, link).

## In audits

- **Evidence gaps** (`framework=own`): a scheduled review whose period ended in the report's period and was never reviewed counts as missing evidence: the control gets the `missing` gap with the reason "N scheduled reviews were missed in the period", and `reviews_due` and `reviews_missed`.
- **Evidence packages and register exports** carry `control_reviews.csv` when any review of a control in scope overlaps the period, with the evidence items each review cites ([EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md#exports-and-acceptance-m156)).
- **The auditor report**'s Our controls table adds **Reviews**: how many of the scheduled reviews whose period ended in the report's period were done, and how many were missed ("3 of 4, 1 missed"; "Not scheduled"; "None due").

## API

- `GET /api/v1/own-controls/{id}/reviews`: the control's schedule (`reviewed`, `accountable`, `can_review`, `periods`, `overdue`), the reported `problem` and every review, newest first. Needs `findings:read`.
- `POST /api/v1/own-controls/{id}/reviews` with `period_start`, `outcome` (`works` or `does_not_work`), `note` and `evidence_item_ids`: records a review and returns the schedule. 403 `not_accountable` for anyone but the accountable person; 409 `not_scheduled`, `period_unknown`, `period_not_started`, `note_required` or `evidence_unknown`.
- `GET /api/v1/control-reviews`: every control's standing (`due`, `overdue`, `next`, `last_review`, `problem`). Needs `findings:read`.
- `GET /api/v1/evidence-calendar?days=90` (1 to 366): the calendar's `entries` (`kind`, `on`, `title`, `detail`, `path`, `overdue`), with `today` and `until`. `GET /api/v1/evidence-calendar.csv?days=90`: the same as CSV. Need `findings:read`.

Data is in `own_control_review` and `own_control_review_evidence` (migration 0086, [DATA_MODEL.md](DATA_MODEL.md)). The `control_reviews` notification event is allowed from migration 0087.
