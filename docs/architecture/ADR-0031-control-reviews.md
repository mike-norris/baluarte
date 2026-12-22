# ADR-0031: Control reviews

- Status: Accepted
- Date: 2026-12-22

## Context

M27 gave the organization its own controls ([ADR-0030](ADR-0030-compliance-officer-platform.md),
[OWN_CONTROLS.md](../OWN_CONTROLS.md)). Each control says who owns it and how often it is
checked, but neither does anything:

- The owner is free text, such as "Platform lead". Baluarte cannot ask that person anything.
- The frequency (continuous, weekly, monthly, quarterly, semiannual, annual) is a label. Nothing
  says when a check is due, whether it was done, or who did it.
- Rules decide whether a control is met from settings and change history. Much of a control's
  operation is outside what an API shows: an access review held, a training run, a process
  followed. Auditors expect the people accountable to confirm, on a schedule, that the control
  still works.
- A full assessment (M15: an assessor's conclusion, approved by a reviewer) exists, but it is
  too heavy to ask of every owner every quarter.

Today the compliance officer chases owners by email and keeps the schedule in a spreadsheet.

## Decision

Settled with the user on 2026-12-22.

- **An accountable person.** A control can name an accountable person with a Baluarte account.
  That person is asked when a review is due. The free-text owner stays as their title or team.
  A control without an accountable person shows as having no one to ask. Changing the
  accountable person is like changing the owner today: it takes effect at once, as a new
  version, without a second approval.
- **A review is the owner's attestation.** The accountable person confirms the control works,
  or says it does not, with a note and, optionally, evidence items. It is one step, recorded
  with the control's version in force, and never changed afterwards. The compliance officer
  sees every review. An approved assessment of the control (M15) also counts as its review for
  the period the assessment falls in.
- **Fixed schedule.** Every control is reviewed on a fixed schedule from its frequency.
  Continuous controls, whose rules decide them all the time, are still reviewed **quarterly**.
  Periods are fixed: a missed review stays due, and is overdue, until it is done. Doing it late
  never moves later due dates. In the user's words: "the missing review should be completed as
  soon as possible and continue as normal."
- **Reminders.** A due review is always in the accountable person's Inbox and on the Compliance
  home. When the deployment has notifications on (M10, off by default), the person is also told
  by email once when a review becomes due and once when it becomes overdue, like an owner's
  overdue notice today. The officer's channels get a daily count.

Choices made while planning, which the user can overturn:

- **Periods follow the fiscal year.** Weekly periods run Monday to Sunday. The others are
  calendar months, and quarters, halves and years counted from the organization's fiscal
  start month (Settings → Organization; January by default). A review is due by the last day of
  its period and can be done from the first day.
- **The first period is the one a control enters.** A new control, or one given an accountable
  person, is due for the period it is in, not for periods before it existed.
- **"Does not work" does not change the status rules give.** A control's status still comes from
  its rules (M27). A review saying it does not work puts the control on the Compliance home as
  "the owner reports a problem", with the note, until a later review says it works. It suggests
  an assessment or a change request.
- **Retired, not applicable and met-outside controls.** Retired and not-applicable controls are
  not due. A control met outside Baluarte is reviewed like any other; its record's review date
  stays as it is.
- **An evidence calendar.** One list, for the next 90 days and anything overdue, of what is due
  when: reviews, evidence items whose freshness ends, records of controls met outside Baluarte
  or out of scope that reach their review date, and exceptions ending. It can be exported as
  CSV.

## Consequences

- New tables hold the accountable person on control versions and the reviews. Reviews are
  append-only, like assessments and control versions. Migrations add tables and columns only.
- The schedule is computed from the frequency, the fiscal start month and the control's
  history, not stored, so a change of frequency applies from the next period. The periods a
  control was due under its old frequency keep their reviews.
- Inbox, the Compliance home, notifications, the evidence calendar and the auditor exports learn
  a new kind of item. Evidence packages carry the reviews, and evidence gaps count a missed
  review as missing evidence for its period.
- The sandbox gains accountable people, past reviews, one missed quarter and one control whose
  owner reports a problem.

## Alternatives

- **Keep the owner as text and send every review to the compliance officer.** Rejected: it keeps
  the chasing outside Baluarte.
- **Only approved assessments count.** Rejected as the default: an assessor and a reviewer every
  quarter for every control is more work than owners will do. Assessments still count.
- **Due dates measured from the last review.** Rejected by the user: a late review would push
  every later date back, and a missed period would disappear.
