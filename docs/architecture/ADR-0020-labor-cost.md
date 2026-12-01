# ADR-0020: CapEx/OpEx and labor cost

- Status: Accepted
- Date: 2026-12-01

## Context

M16 records approved time per person ([ADR-0019](ADR-0019-time-capture.md)). Finance needs that time priced at effective rates and split into capital and operating expense under a capitalization policy. The figures for a month must be reproducible after it closes, and pay must stay visible only to the people entitled to see it.

## Decision

- **A `finance` role**, mapped from its own IdP groups. It alone manages and reads rates and costs, approves classifications and closes periods. Administrators do not see pay unless they are also in a finance group.
- **One reporting currency**, deployment-wide. Rates may be in any currency. Finance enters dated exchange rates, each cost records the one it used, and a missing exchange rate leaves the cost unpriced rather than guessed.
- **Engineering proposes, finance approves.** Only finance-approved classifications produce CapEx. Unclassified time is pending, never assumed capital.
- **The most specific approved classification wins**: issue, then epic, then project, then work category. A category marked always OpEx, and a project's preliminary or post-implementation phase, override them.
- **Only approved time is priced.** Amounts are decimal, rounded half-even once per line, and totals are sums of lines.
- **Calendar months are closed.** A close freezes the calculation. Anything later is a dated adjustment in the next open month that points back, and reopening is audited.

## Consequences

- Finance sets the reporting currency, rates and policies before any amount is actual.
- Costs are only as complete as approvals, and the reports say so: they show provisional, unpriced and outstanding amounts.
- Pay is personal data under the same retention as time ([ADR-0010](ADR-0010-time-tracking-personal-data.md)).

## Revisit when

Organizations need fiscal calendars other than calendar months (planned with M19 reporting), multiple reporting currencies or legal entities, or rates by role rather than by person.
