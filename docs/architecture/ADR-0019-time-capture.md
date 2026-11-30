# ADR-0019: Time capture and engineering approval

- Status: Accepted
- Date: 2026-11-30

## Context

Baluarte reads time logged in GitLab, by username, but has no time of its own and no approval (FR for developer time tracking). Labor cost (M17) needs approved time per person, work outside issues, and a way to correct approved time without losing what was approved. Time is personal data ([ADR-0010](ADR-0010-time-tracking-personal-data.md)).

## Decision

- **People are records kept by administrators**, linking a Baluarte user (or none) to provider usernames. A matching sign-in through the same GitLab is only a suggestion; an imported log counts for a person only through a confirmed link.
- **One source of record for issue time per person, from an effective date**: either provider logs or Baluarte entries, never both. Work outside issues is always entered in Baluarte. Baluarte never matches entries heuristically to remove duplicates.
- **Each person has an assigned time approver**, with an optional backup. A person never approves their own time, except in development mode, which is recorded. An administrator stepping in is audited.
- **The timesheet period is deployment-wide**: weekly from a chosen weekday, or monthly. People work in their own time zone, and timers split at their local midnight.
- **Submitted and approved timesheets never change.** A correction is a new version, approved again, and the approved version stays readable with the differences.
- Hours are never inferred from activity.

## Consequences

- Administrators set up people, links, sources and approvers before time can be submitted.
- Approvers have a weekly or monthly queue, like reviewers elsewhere.
- Native descriptions are stored, unlike imported summaries (which are kept only as digests). They are personal data, so they are covered by retention and the time-per-person access rules.

## Revisit when

Organizations need a period per workspace, approval by project rather than reporting line, or time from providers without usernames.
