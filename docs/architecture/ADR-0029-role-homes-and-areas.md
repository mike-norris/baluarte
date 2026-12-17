# ADR-0029: Role homes, seven areas and no dead ends

- Status: Accepted
- Date: 2026-12-16

## Context

Baluarte grew one page per feature. An administrator sees 37 menu items in 11 sections and a
developer 26; everyone lands on the same compliance dashboard; pages open on filters and forms;
several warnings stack on every page; and states such as "missing" or "not met" often offer no
next step. A walk through the sandbox as each persona is recorded in
[UX_REVIEW.md](../UX_REVIEW.md).

## Decision

- **A home for each role.** Sign-in lands on a Home built for the person's job (My week, Team
  pulse, Fix queue, Audit readiness, Month close, System health). People with several roles get
  one tab per role. Today's dashboard becomes Posture.
- **Seven areas.** Navigation is Home, Fix, Change, Audit, Plan, Team and Admin, with each
  area's pages as tabs inside it. Areas a role cannot use are hidden. Old addresses redirect.
- **One rotating attention strip.** Notices become one strip that shows a message for 10 seconds
  and then the next, in a loop, with previous and next buttons and an acknowledge button that
  hides a message for 2 days unless it gets worse. Rotation pauses on hover or focus and with
  reduced motion.
- **No dead ends.** Every failing, missing or stale state has a next step: Baluarte's own action
  where one exists, otherwise a link to the provider page where the change is made, pointed at
  the right project, repository, setting or member.
- **Trends and habits.** Every summary number carries its direction over time; homes show what
  changed since the last visit and the role's weekly routine.

## Consequences

- Navigation, page layouts and wording change for everyone; help topics, screenshots and the
  sandbox walk-throughs are rewritten with them.
- Acknowledged strip messages are stored per person, so a new table records them with an expiry.
- Deep links depend on the provider's page addresses, which can change without notice; they are
  built in one place per provider and tested against recordings.
- Summaries with deltas and "since your last visit" need small new API reads; nothing else in
  the API changes.

## Revisit when

People ask to choose their own home, or a provider's settings pages move often enough that deep
links are a maintenance burden.
