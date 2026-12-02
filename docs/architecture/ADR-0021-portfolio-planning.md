# ADR-0021: Portfolio planning

- Status: Accepted
- Date: 2026-12-02

## Context

M16 and M17 record approved time and price it ([ADR-0019](ADR-0019-time-capture.md), [ADR-0020](ADR-0020-labor-cost.md)). Managers need to plan cross-team work on top of GitLab and GitHub, track delivery and dependencies, and review the time, budget and labor cost behind each initiative. Pay must stay restricted as in M17, and live writes to providers stay off unless explicitly enabled.

## Decision

- **Plans live in Baluarte and link to provider work read-only.** GitLab and GitHub keep the work; Baluarte keeps portfolios, programs, initiatives, milestones, dependencies, risks, teams, allocations and budgets. Delivery status is read from the providers, and nothing is written back.
- **Fixed levels:** portfolio, program, initiative and milestone, each with one parent. Products are labels on initiatives.
- **One initiative per work item at a time.** The most specific link wins (issue, then epic, then project), and links are effective-dated, so time and cost roll up without double counting.
- **Estimates are kept apart from actuals.** Allocations and estimated cost are plans. Only approved time and M17 cost lines are actual.
- **Budgets per initiative**, versioned and set by finance. Budgets by department, cost center and fiscal calendar come with M19 ([ADR-0022](ADR-0022-reporting.md)).
- **Managers see cost aggregates only.** A `portfolio:costs` permission gives initiative totals, the CapEx/OpEx split and budget versus actual. It never gives lines, people or rates, and totals drawn from fewer than three people are withheld.

## Consequences

- Plans must be linked to work to show time or cost; unlinked time is reported as unassigned.
- A provider-side reorganization (an issue moved to another epic) changes attribution only through link records, never silently.
- Small initiatives may show hours to managers but withhold money until they involve three people.

## Revisit when

Organizations want plans written back to providers (milestones or labels), planning items nested deeper than the fixed levels, or budgets owned outside finance.
