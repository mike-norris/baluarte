# CapEx/OpEx and labor cost

Roadmap M17. Decided in [ADR-0020](architecture/ADR-0020-labor-cost.md).

M16 gave Baluarte approved time per person ([TIME_CAPTURE.md](TIME_CAPTURE.md)). M17 prices it. Finance keeps capitalization policies and classifies work as capital (CapEx) or operating (OpEx) expense. Finance keeps effective-dated rates for employees and contractors. Baluarte multiplies approved time by the rate in force and splits the result by the approved classification. Finance then closes each month, so the figures reported for it can be reproduced later.

Baluarte calculates and records; it does not decide accounting treatment. No work is assumed to qualify for capitalization: time with no approved classification is reported as pending, never as CapEx. Costs are never calculated from unapproved time, from activity, or from estimates presented as actuals.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M17.1 | The `finance` role; the reporting currency and dated exchange rates; effective-dated rates per person (employee or contractor, currency, loaded cost); rate visibility limited to finance (migration `0060`) | Planned |
| M17.2 | Capitalization policies with versions and effective dates; classifications by project, epic, issue and work category, with percentages and rationale, proposed by engineering and approved by finance; project phases (migration `0061`) | Planned |
| M17.3 | Cost calculation: approved timesheet lines priced and classified, as actual, provisional, estimated or unpriced, with missing rates and conversions flagged; decimal arithmetic and documented rounding | Planned |
| M17.4 | Period closing: monthly close that freezes the calculation, audited reopening, and dated adjustments for time approved or corrected after close (migration `0062`) | Planned |
| M17.5 | Reconciliation and finance exports: hours and costs by developer and by project and epic, which reconcile to the same total without double counting; CSV and JSON exports traceable to entries, rates, classifications and approvals | Planned |
| M17.6 | Acceptance: the requirements' time and finance workflow end to end, reproducible after the period closes | Planned |

## Finance role and rates (M17.1)

- **A new role, `finance`**, mapped from its own IdP groups like `admin`, `analyst`, `auditor` and `manager`. Finance classifies work, manages rates and exchange rates, closes and reopens periods, and reads and exports costs. Administrators do not see rates unless they are also in a finance group. Being an administrator does not give access to pay.
- **Permissions:**
  - `rates:read` and `rates:manage`: finance only.
  - `costs:read` and `costs:export`: finance only. Costs per person reveal rates, so they are rate data.
  - `classifications:propose`: admin, manager and finance.
  - `classifications:approve`, `policies:manage` and `periods:close`: finance only.
- **Rates** (`labor_rate`): per person, effective from a date, with:
  - the kind: `employee` or `contractor`;
  - an hourly amount and its currency (ISO 4217);
  - a loaded-cost factor (benefits, taxes and overhead), default 1.0, with the factor applied recorded on each cost.

  A new rate supersedes the old one from its date. Rates are never edited or deleted, only superseded or ended. A rate cannot take effect inside a closed period (M17.4).
- **The reporting currency** is one, deployment-wide, set by finance. It is chosen before the first rate and changes only when no period is closed.
- **Exchange rates** (`exchange_rate`): from a currency to the reporting currency, effective from a date, entered by finance with a source note. A cost uses the latest rate on or before its work date, and records which one it used. With no rate, the cost is **unpriced** and flagged, never converted at a guess.
- **Audited** as `rate.*` and `exchange_rate.*`, with amounts, which are visible only to finance in the audit log. Rates are personal data, covered by retention like time ([ADR-0010](architecture/ADR-0010-time-tracking-personal-data.md)).

## Classification (M17.2)

- **Capitalization policies** (`capitalization_policy` and its versions): a named policy, kept by finance, with versions that each have an effective date and text, such as the criteria under ASC 350-40 or IAS 38. Every approved classification cites the policy version it was made under. Old versions stay readable.
- **Classifications** (`cost_classification`) target a project, an epic, an issue or a work category, from an effective date, with:
  - a treatment: `capex`, `opex` or `mixed`, where `mixed` carries a CapEx percentage from 0 to 100 and the rest is OpEx;
  - a rationale;
  - a state: `proposed`, `approved`, `rejected` or `superseded`.
- **Engineering proposes, finance approves.** An administrator or manager proposes, with a rationale. A finance user approves or rejects, citing a policy version, and may change the treatment, which is recorded as its own decision. A finance user may also propose, but never approves their own proposal, except in development mode, recorded as `development_review` as elsewhere. Only approved classifications are used for costs; a proposal is shown beside them, never applied.
- **Which classification applies to an hour of approved time:** the most specific approved classification wins:
  1. A work category that finance marks **always OpEx** (for example maintenance, support or training) wins everywhere.
  2. Then the issue.
  3. Then its epic (the top-level ancestor read for the issue).
  4. Then the project.
  5. Then the work category, for time with none of these classified.
  6. Anything else is **pending**.

  A project's **phase** (`preliminary`, `development` or `post_implementation`, dated, kept by finance) makes its time OpEx in the preliminary and post-implementation phases, whatever the project, epic or issue says. Each cost records the classification and phase that applied, and why.
- **Routed for review:** pending time, proposals awaiting approval, and classifications whose policy version has been superseded are listed for finance, with hours, like the approver queues elsewhere.
- **Audited** as `classification.*`, `policy.*` and `phase.*`.

## Cost calculation (M17.3)

- **Only approved time is priced.** The input is the lines of approved timesheet versions (M16.4), day by day, in the person's time zone. Submitted and unsubmitted time is shown as hours only, never priced.
- **Each priced line becomes a cost record:**
  - hours;
  - the rate, its currency and loaded factor;
  - the exchange rate used;
  - the amount in the rate's currency and in the reporting currency;
  - the classification and phase that applied;
  - the CapEx and OpEx amounts;
  - the timesheet version and line digest it came from.
- **States of an amount:**
  - `actual`: approved time, a rate, a conversion where needed, and an approved classification.
  - `provisional`: priced, but its classification is pending or only proposed.
  - `estimated`: reserved for M18 plans. Never mixed into actuals, and never produced from time.
  - `unpriced`: no rate for the person on that day, or no exchange rate. Hours are kept and the reason is flagged.
- **Leave** is reported as hours and not priced. A loaded rate already accounts for paid leave, and pricing leave would count it twice.
- **Arithmetic** is decimal throughout, never floating point. Hours are minutes ÷ 60, kept to 4 decimal places. Amounts are rounded half-even to the currency's minor unit once, at the line. Totals are sums of rounded lines, so a total always equals the sum of what it drills down to.
- **No double counting:** each minute belongs to exactly one line, each line to one person, one day and one work target. An epic's total is the sum of its issues' lines plus lines on the epic itself, and a project's total is the sum of its lines. A line is never counted under both an epic and a project rollup at the same level.

## Period closing (M17.4)

- **Accounting periods are calendar months**, whatever the timesheet period. A weekly timesheet that spans a month end is split by work date into the two months.
- **Closing a month** (finance) records the calculation as it stands: every cost record for the month is frozen with the timesheet versions, rates, exchange rates, classifications and policy versions it used. Time not approved by then is left out and listed in the close as outstanding.
- **After close:**
  - The closed month never changes.
  - Time approved later for a closed month, a correction to an approved timesheet in it, or a rate or classification change effective in it is posted as an **adjustment** in the next open month. The adjustment is dated and points back to the original month and the record it adjusts.
  - Reports show the closed month as closed, with its adjustments beside it.
- **Reopening** is finance-only, needs a reason, and is audited. Everything posted after the close stays traceable. Closing again records a new close, and the earlier one stays readable.
- **Locked while closed:** no rate, exchange rate, classification or phase can take effect inside a closed month. Changes take effect from the first open day instead, or are posted as adjustments.
- **Audited** as `period.closed`, `period.reopened` and `period.adjustment_posted`.

## Reconciliation and exports (M17.5)

- **Reconciliation per month:** hours and costs by developer, and by project and epic. Both views sum to the same total and are shown side by side, with a difference of zero or an explanation. Each also shows:
  - pending, provisional and unpriced amounts;
  - missing time (M16.5);
  - pending approvals.
- **Drill-down:** every total opens to its cost records, and each record to its timesheet line, rate, exchange rate, classification, policy version and approvals.
- **Exports** (`costs:export`, audited) as CSV and JSON Lines, with a manifest and digests in the style of evidence exports, suitable for finance review and accounting import. They are never part of audit-period evidence packages, because they contain pay.
- Fuller reporting comes in M19: cost centers, departments, budgets, capitalization schedules, fiscal calendars and dashboards.

## Acceptance (M17.6)

The requirements' workflow, as an automated test:

1. A developer records project time, and engineering approves it.
2. Finance approves the CapEx/OpEx allocation.
3. Baluarte calculates costs using effective rates, including a contractor in another currency.
4. A monthly report reconciles totals by developer and by project and epic.
5. Finance closes the month.
6. A later correction is posted as a traceable adjustment.
7. The closed month's figures are reproduced unchanged from the export.
