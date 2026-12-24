# CapEx/OpEx and labor cost

Roadmap M17. Decided in [ADR-0020](architecture/ADR-0020-labor-cost.md).

M16 gave Baluarte approved time per person ([TIME_CAPTURE.md](TIME_CAPTURE.md)). M17 prices it. Finance keeps capitalization policies and classifies work as capital (CapEx) or operating (OpEx) expense. Finance keeps effective-dated rates for employees and contractors. Baluarte multiplies approved time by the rate in force and splits the result by the approved classification. Finance then closes each month, so the figures reported for it can be reproduced later.

Baluarte calculates and records; it does not decide accounting treatment. No work is assumed to qualify for capitalization: time with no approved classification is reported as pending, never as CapEx. Costs are never calculated from unapproved time, from activity, or from estimates presented as actuals.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M17.1 | The `finance` role; the reporting currency and dated exchange rates; effective-dated rates per person (employee or contractor, currency, loaded cost); rate visibility limited to finance (migration `0060`) | Done |
| M17.2 | Capitalization policies with versions and effective dates; classifications by project, epic, issue and work category, with percentages and rationale, proposed by engineering and approved by finance; project phases (migration `0061`) | Done |
| M17.3 | Cost calculation: approved timesheet lines priced and classified, as actual, provisional, estimated or unpriced, with missing rates and conversions flagged; decimal arithmetic and documented rounding | Done |
| M17.4 | Period closing: monthly close that freezes the calculation, audited reopening, and dated adjustments for time approved or corrected after close (migration `0062`) | Done |
| M17.5 | Reconciliation and finance exports: hours and costs by developer and by project and epic, which reconcile to the same total without double counting; CSV and JSON exports traceable to entries, rates, classifications and approvals | Done |
| M17.6 | Acceptance: the requirements' time and finance workflow end to end, reproducible after the period closes | Done |

## Finance role and rates (M17.1)

- **A new role, `finance`**, mapped from its own IdP groups like `admin`, `analyst`, `auditor` and `manager`. Finance classifies work, manages rates and exchange rates, closes and reopens periods, and reads and exports costs. Administrators do not see rates unless they are also in a finance group. Being an administrator does not give access to pay.
- **Permissions:**
  - `rates:read` and `rates:manage`: finance only.
  - `costs:read` and `costs:export`: finance only. Costs per person reveal rates, so they are rate data.
  - `classifications:propose`: admin, manager and finance.
  - `classifications:approve`, `capitalization:manage` (policies and project phases) and `periods:close`: finance only.
- **Rates** (`labor_rate`): per person, effective from a date, with:
  - the kind: `employee` or `contractor`;
  - an hourly amount and its currency (ISO 4217);
  - a loaded-cost factor (benefits, taxes and overhead), default 1.0, with the factor applied recorded on each cost.

  A new rate supersedes the old one from its date. Rates are never edited or deleted, only superseded or ended. A rate cannot take effect inside a closed period (M17.4).
- **The reporting currency** is one, deployment-wide, set by finance. It is chosen before the first rate and changes only when no period is closed.
- **Exchange rates** (`exchange_rate`): from a currency to the reporting currency, effective from a date, entered by finance with a source note. A cost uses the latest rate on or before its work date, and records which one it used. With no rate, the cost is **unpriced** and flagged, never converted at a guess.
- **Audited** as `rate.*` and `exchange_rate.*`. Rates are personal data, covered by retention like time ([ADR-0010](architecture/ADR-0010-time-tracking-personal-data.md)).

### As built (M17.1)

- **The role:** `finance`, from `BALUARTE_OIDC_FINANCE_GROUPS` (Helm `auth.oidc.financeGroups`, or Finance groups in the stored sign-in settings). It holds the common read permissions, `time:read`, `rates:read` and `rates:manage`. Administrators hold every other permission, but not `rates:*`. Rates are deployment-wide, read and changed only while acting in the default workspace.
- **Tables** (migration `0060`): `reporting_currency`, `exchange_rate` and `labor_rate` ([DATA_MODEL.md](DATA_MODEL.md)). Amounts are `numeric`: an hourly amount to 4 decimal places, a loaded factor from 1 to 10 to 4 places, and an exchange rate to 10 places. They travel as decimal strings in the API, never as floating point.
- **What the database enforces:**
  - The reporting currency's history is append-only.
  - Rates and exchange rates are only ended, once, with who ended them and why. They are never rewritten or deleted.
  - There is one open rate per person and date, and one open exchange rate per currency pair and date.
- **The reporting currency** changes only while no open exchange rate is to it, so no recorded conversion is reinterpreted. Once a month is closed it cannot change at all (M17.4).
- **The audit log never holds pay.**
  - `rate.added` records the person, kind, currency and date; `rate.ended` records the person, date and reason. Neither carries an amount, because the audit log is read by administrators and auditors, who do not hold `rates:read`. The amounts are in `labor_rate`, whose rows record who added and who ended them.
  - `exchange_rate.added` and `exchange_rate.ended` include the rate, since an exchange rate is not pay.
  - `reporting_currency.set` records the new currency and the one it replaced.
- **Missing rates are flagged:** `GET /finance/people?on=` lists everyone with the rate in force on a day, and counts the active people with no rate and those whose rate's currency has no exchange rate.
- **The Rates page** (Finance in the sidebar, `rates:read`) shows the reporting currency, rates in force today with the missing ones flagged, rate history and exchange rates. With `rates:manage`, it also lets finance set the currency and add or end rates and exchange rates.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/currency` | `rates:read` | The reporting currency (null until set) and its history |
| `POST /api/v1/finance/currency` | `rates:manage` + CSRF | `currency` (ISO 4217), `reason`. 409 `unchanged` or `exchange_rates_open`; 422 `currency` |
| `GET /api/v1/finance/exchange-rates` | `rates:read` | `currency`, `include_ended` |
| `POST /api/v1/finance/exchange-rates` | `rates:manage` + CSRF | `currency`, `rate` (one unit in the reporting currency), `effective_from`, `source`. 409 `no_reporting_currency`, `same_currency` or `already_set` |
| `POST /api/v1/finance/exchange-rates/{id}/end` | `rates:manage` + CSRF | `reason`. 409 `already_ended` |
| `GET /api/v1/finance/rates` | `rates:read` | `person_id`, `include_ended`; newest first, with `loaded_hourly` |
| `POST /api/v1/finance/rates` | `rates:manage` + CSRF | `person_id`, `kind`, `hourly_amount`, `currency`, `loaded_factor` (default 1), `effective_from`, `note`. 409 `already_set`; 422 `unknown_person`, `loaded_factor`, `hourly_amount` |
| `POST /api/v1/finance/rates/{id}/end` | `rates:manage` + CSRF | `reason`. 409 `already_ended` |
| `GET /api/v1/finance/people` | `rates:read` | `on` (default today): each person with the rate in force, `missing_rates` and `missing_conversions` |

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

  With an approved [label map](#label-map-m29) in force, labels come between these (M29.2): see [Classification from labels](#as-built-m292).
- **Routed for review:** pending time, proposals awaiting approval, and classifications whose policy version has been superseded are listed for finance, with hours, like the approver queues elsewhere.
- **Audited** as `classification.*`, `capitalization_policy.*` and `phase.set`.

### As built (M17.2)

- **Tables** (migration `0061`): `capitalization_policy`, `capitalization_policy_version`, `cost_classification` and `project_phase` ([DATA_MODEL.md](DATA_MODEL.md)).
- **What the database enforces:**
  - Policy versions and phases are append-only. A policy is never deleted; only its name and whether it is archived change.
  - A classification's target, date, rationale and proposal never change. It moves once from `proposed` to `approved`, `rejected` or `withdrawn`, and once from `approved` to `superseded`.
  - An approval cites a policy version. Treatment and percentage agree: CapEx is 100, OpEx 0, and mixed from 1 to 99.
  - There is one open proposal and one approved classification per target and date. Approving again for the same target and date supersedes the earlier approval, which stays readable.
- **Targets** are named the way time entries name work: `group/project`, `group/project#12` or `group&5`, or a work category key. Merge requests are not classified by finance: their time follows their labels or the issue they close (M29.2), then the project. Forms find them by title with the work item search (M21.3, [Forms and actions](FORMS_AND_ACTIONS.md#as-built-m213)); a reference typed in full still works.
- **An issue's epic** is its top-level ancestor as last read from GitLab (`issue_context`), when that ancestor is an epic whose group is in the inventory. Native time on an epic uses the epic directly.
- **Changing the treatment** at approval needs a note. So does a rejection. The proposal's treatment and percentage stay beside the decision.
- **Permissions:**
  - Proposals, the queue, policies and phases are readable with `classifications:propose`, held by administrators, managers and finance.
  - Proposers withdraw only their own proposals.
  - All of this is deployment-wide, from the default workspace. A manager may propose for any project, as finance approves every proposal.
- **The queue** (`GET /finance/classifications/queue`, default from the first of the month two months back to today, up to a year) lists:
  - approved time (leave excluded) with no approved classification, by the most specific target it could be classified by, with any waiting proposal;
  - proposals waiting for finance;
  - approved classifications citing a policy version that a later version has replaced.
- **The Classifications page** (Finance in the sidebar) shows the queue, a proposal form, a "What applies" check, the classifications with their decisions, and policies and phases. With `classifications:approve`, finance can approve or reject. With `capitalization:manage`, it can add policies, versions and phases.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/policies` | `classifications:propose` | `archived`; each policy with its versions, newest first |
| `POST /api/v1/finance/policies` | `capitalization:manage` + CSRF | `name`, `body`, `effective_from`: the policy and version 1. 409 `name_taken` |
| `POST /api/v1/finance/policies/{id}/versions` | `capitalization:manage` + CSRF | `body`, `effective_from`. 409 `archived` |
| `POST /api/v1/finance/policies/{id}/archive` | `capitalization:manage` + CSRF | |
| `GET /api/v1/finance/phases` | `classifications:propose` | |
| `POST /api/v1/finance/phases` | `capitalization:manage` + CSRF | `project` (a reference), `phase`, `effective_from`, `reason`. 409 `already_set` |
| `GET /api/v1/finance/classifications` | `classifications:propose` | `state` (repeatable) |
| `POST /api/v1/finance/classifications` | `classifications:propose` + CSRF | `reference` or `category`, `treatment`, `capex_percent` (mixed), `effective_from`, `rationale`, `always_opex`. 409 `already_proposed`; 422 `target`, `capex_percent`, `always_opex` |
| `POST /api/v1/finance/classifications/{id}/approve` | `classifications:approve` + CSRF | `policy_version_id`, optional `treatment`, `capex_percent`, `note` (required when the treatment changes). 403 on one's own |
| `POST /api/v1/finance/classifications/{id}/reject` | `classifications:approve` + CSRF | `note`. 403 on one's own |
| `POST /api/v1/finance/classifications/{id}/withdraw` | `classifications:propose` + CSRF | One's own proposal only (403) |
| `GET /api/v1/finance/classifications/applies` | `classifications:propose` | `reference` and, or, `category`, `on`: the treatment and where it comes from |
| `GET /api/v1/finance/classifications/queue` | `classifications:propose` | `since`, `until` |

## Label map (M29)

Decided in [ADR-0032](architecture/ADR-0032-classification-from-labels.md). Engineering often records whether work is capital or operating expense as labels on its epics, issues, tasks and stories. The label map lets finance say once what each of the organization's labels means, instead of classifying each item again. Baluarte never ships label names: the map holds whatever labels the organization uses.

- **An item's own label wins.** A story, issue or task with no mapped label takes its epic's (its top-level ancestor, when that is an epic). Its own mapped label overrides the epic's.
- **Every epic needs a classification.** An epic with no mapped label, its unlabelled items, an unlabelled item with no epic, and an item whose labels map to different treatments are flagged for finance. Flagged time is never defaulted to OpEx.
- **Finance approves the map, not each item.** Finance proposes a version from a date, citing a capitalization policy version; another finance user approves or rejects it.

### As built (M29.1)

- **Tables** (migration `0088`): `label_map_version`, `label_map_entry`, `epic_context`, and `labels` on `issue_context` ([DATA_MODEL.md](DATA_MODEL.md)). Labels are read with time collection ([TIME_TRACKING.md](TIME_TRACKING.md#collection)).
- **What the database enforces:**
  - Entries never change. A version's date, policy version, rationale and proposer never change; it moves once from `proposed` to `approved`, `rejected` or `withdrawn`, and once from `approved` to `superseded`.
  - One version waits for a decision at a time, and one is approved per date: approving another from the same date supersedes it. The approved version with the latest date on or before a day is in force.
  - Treatment and percentage agree, as for classifications: CapEx 100, OpEx 0, mixed 1 to 99.
- **Matching.** A label matches an entry by its full name, ignoring case; scoped labels are matched by their full name too. Labels the map does not name are ignored. A label appears once per version (case ignored), up to 500 labels. The effective date must be in an open month, at proposal and at approval.
- **How labels classify a work item** (`finance.labels.resolve`), shown as the source of its time:

| Source | Meaning | Flagged |
|---|---|---|
| `label` | The item's own mapped label | No |
| `epic_label` | No mapped label on the item; its epic's | No |
| `conflict` | The item's labels map to different treatments (CapEx and OpEx, or two different mixed shares); its epic does not stand in | Yes |
| `epic_conflict` | No mapped label on the item; its epic's labels conflict | Yes |
| `epic_unclassified` | Neither the item nor its epic has a mapped label, or time on an epic with none | Yes |
| `epic_unknown` | No mapped label on the item, and its epic's labels have not been read (or its group is not in the inventory) | Yes |
| `no_epic` | No mapped label and no epic | Yes |
| `not_read` | The item's own labels have not been read yet | Yes |

- **Coverage** applies a map to approved time (leave excluded) from `since` to `until`. By default that is the open months: from the day after the last closed month, or from the first of the month two months back when none is closed, to today; at most a year. It reports the minutes on work items by source, the minutes on a project or work category alone (which labels never classify), the flagged items and the flagged epics with their time (200 of each, most time first), and the map's labels no item or epic with time carries. An issue's labels are those last read with its context, or those recorded with the time log when its context has not been read. A merge request's are those last read with its context, or those recorded with its time log when its context has not been read, so time recorded in Baluarte on a merge request is classified once its context is collected (M29.5); with no mapped label of its own it takes the issue it closes (M29.2).
- **Permissions.** Versions and coverage are readable with `classifications:propose` (administrators, managers and finance). Proposing, withdrawing and previewing need `capitalization:manage`; deciding needs `classifications:approve`, never on one's own version (development mode allows it, recorded as `development_review`). Deployment-wide, from the default workspace. Changes are audited as `label_map.proposed`, `.approved`, `.rejected`, `.withdrawn` and `.superseded`.
- **The Label map page** (Team in the sidebar, `/label-map`) shows a version waiting for a decision with its coverage, the version in force with its coverage, a form to propose a new version (prefilled from the one in force, with *Preview coverage*; not on phones), and every version with its decision.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/label-maps` | `classifications:propose` | Every version with its entries, newest first |
| `POST /api/v1/finance/label-maps` | `capitalization:manage` + CSRF | `entries` (`label`, `treatment`, `capex_percent` for mixed), `effective_from`, `policy_version_id`, `rationale`. 409 `already_proposed`, `closed_period`; 422 `label`, `entries`, `capex_percent`, `policy_version_id` |
| `POST /api/v1/finance/label-maps/{id}/approve` | `classifications:approve` + CSRF | Optional `note`. 403 on one's own |
| `POST /api/v1/finance/label-maps/{id}/reject` | `classifications:approve` + CSRF | `note`. 403 on one's own |
| `POST /api/v1/finance/label-maps/{id}/withdraw` | `capitalization:manage` + CSRF | One's own version only (403) |
| `POST /api/v1/finance/label-maps/preview` | `capitalization:manage` + CSRF | `entries`, optional `since`, `until`: the coverage of a draft. Stores nothing |
| `GET /api/v1/finance/label-maps/coverage` | `classifications:propose` | `version_id` (default: the version in force on `until`, or no map), `since`, `until`. 404 for an unknown version; 422 `range` |

### As built (M29.2)

- **Classification from labels.** For each day of approved time, the approved map in force that day classifies its work item. The first of these that applies is used:
  1. a work category that is always OpEx;
  2. with a mapped label on the item or its epic, or labels that conflict:
     1. finance's approved classification of the issue;
     2. the item's own mapped label (source `label`);
     3. finance's approved classification of the epic;
     4. the epic's mapped label (source `epic_label`);
  3. otherwise, as in M17.2: the project's phase, then the issue, epic, project and work category classifications.

  With no map in force, or no mapped label on the item or its epic, classification is exactly as before. A preliminary or post-implementation phase therefore makes unlabelled time OpEx, not time a label classifies.
- **Conflicts wait for finance.** Time on an item whose labels conflict stays pending, never CapEx, until finance classifies the issue; neither the epic nor the project stands in. When the epic's labels conflict, a classification of the issue or of the epic settles it.
- **Merge requests** with a mapped label of their own use it. Otherwise they follow the lowest-numbered issue of their own project that they close, as GitLab reports it, with that issue's epic; then the project. Native time on a merge request has no labels of its own in Baluarte, so it follows the issue.
- **Recorded on every cost.** Each cost line carries `classified_by` (now also `label` or `epic_label`), the label map version and the policy version it cites, the mapped labels, and `label_source`: how the map in force saw the item, classified or flagged ([sources](#as-built-m291)). The month close freezes `label_map_version_id` on each line (migration `0089`), the reconciliation shows it, and the finance export adds it to `lines.csv` and `lines.jsonl`.
- **Closed months never change.** A label changed after a close, or a new map version, is a difference between the frozen line and today's calculation, and posts as an adjustment at the next close, as classification changes do.
- **Where it shows.** Labor cost lines say *by its label* or *by its epic's label* with the labels, and why pending time is pending. *What applies* on the Classifications page names the labels, or why they leave the time pending. The Label map page shows coverage and the flagged epics and items.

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

### As built (M17.3)

- **Computed, not stored.** Costs are calculated on request from approved timesheet lines, rates, exchange rates and classifications, so they always reflect the records in force. M17.4 freezes them when a month closes. There is no migration.
- **Hours** are the line's rounded minutes, as approved. Minutes ÷ 60 is kept to 4 decimal places, half-even.
- **Amounts:**
  - The amount in the rate's currency is hours × hourly amount × loaded factor, rounded half-even to that currency's minor unit (ISO 4217: 2 places, 0 for JPY, KRW and the like, 3 for BHD, KWD and the like).
  - The reporting amount is the same product, unrounded, × the exchange rate, rounded once.
  - CapEx is the reporting amount × the CapEx percentage, rounded once. OpEx is the reporting amount less CapEx, so the two always add up to the line.
- **States:**
  - `actual`: priced and classified.
  - `provisional`: priced, with the classification pending. Its amount counts towards neither CapEx nor OpEx.
  - `unpriced`, with a `reason`: `no_rate`, `no_reporting_currency` or `no_exchange_rate`. Its hours still count.
  - `estimated` is not produced from time. M18.5 uses it for planned hours priced at the rates in force, kept apart from actuals ([PORTFOLIO.md](PORTFOLIO.md#time-budgets-and-cost-m185)).
- **Totals** add up lines: hours, unpriced hours, actual (CapEx and OpEx) and provisional, with unpriced lines counted by reason. Totals per person sum to the overall totals.
- **Each line carries its sources:** the timesheet and version, the line digest, the rate and exchange rate ids, and the classification, policy version and phase that applied.
- **`costs:read`** is finance only, and deployment-wide from the default workspace. Each read is audited as `costs.viewed` with the filters only.
- **The Labor cost page** (Finance in the sidebar) shows a month's totals, totals by person and the priced lines.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/costs` | `costs:read` | `since`, `until` (default the current month; up to a year), `person_id`, `with_lines` (default true): totals, totals by person, leave hours and lines. 422 `range` |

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

### As built (M17.4)

- **Closing** (`periods:close`, finance only) takes a whole calendar month that has ended, in order: the first close can be any month, and each later one is the month after the latest closed month. It records:
  - the month's cost lines, as M17.3 calculates them, in `period_cost_line`, each with its rate, exchange rate, classification, policy version and amounts;
  - the totals, and a SHA-256 digest of the frozen lines;
  - timesheet periods overlapping the month that are not approved (`outstanding`), which are left out.
- **Line keys.** A line is named across timesheet versions by person, source record and day, so a correction is compared with the line it replaces.
- **Adjustments.** What each closed month records is its frozen lines plus adjustments already posted for it. When a later month closes, every difference from what the month would be now is posted as a `cost_adjustment`:
  - `added`: time approved after the close;
  - `changed`: a correction, an ended rate or exchange rate, or a classification approved after the close;
  - `removed`: time no longer approved.
  Each holds deltas of hours, amount, CapEx, OpEx and provisional amount, rounded to the reporting currency, and points to the month, the frozen line and the close that posted it. `GET /finance/periods` shows the differences waiting to be posted.
- **Locks.** No rate, exchange rate, phase or classification proposal can take effect on a day in a closed month (409 `closed_period`); the reporting currency cannot change once any month is closed (409 `periods_closed`). A classification proposed before the close can still be approved; its effect is posted as an adjustment.
- **Reopening** is for the latest closed month only, with a reason (409 `not_latest`). The close stays readable with who reopened it and why; its adjustments stop counting, so they are waiting again, and closing the month again records a new close.
- **Never rewritten.** Triggers refuse changes to closes (other than reopening once), frozen lines and adjustments, and refuse deletes.
- **Audited** as `period.closed`, `period.reopened` and `period.adjustment_posted` (no amounts).
- **The Closing page** (Finance in the sidebar) closes and reopens months and lists closes and changes waiting to be posted. The Labor cost page says when a month is closed.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/periods` | `costs:read` | Closes (newest first, reopened ones included), the next month to close and adjustments waiting to be posted |
| `GET /api/v1/finance/periods/{YYYY-MM}` | `costs:read` | The close in force: frozen lines, adjustments to it posted by later closes, and adjustments it posted. 404 when not closed |
| `POST /api/v1/finance/periods` | `periods:close` | `month` (`YYYY-MM`), `note`. 409 `not_ended`, `already_closed`, `out_of_order` |
| `POST /api/v1/finance/periods/{YYYY-MM}/reopen` | `periods:close` | `reason`. 409 `not_closed`, `not_latest` |

## Reconciliation and exports (M17.5)

- **Reconciliation per month:** hours and costs by developer, and by project and epic. Both views sum to the same total and are shown side by side, with a difference of zero or an explanation. Each also shows:
  - pending, provisional and unpriced amounts;
  - missing time (M16.5);
  - pending approvals.
- **Drill-down:** every total opens to its cost records, and each record to its timesheet line, rate, exchange rate, classification, policy version and approvals.
- **Exports** (`costs:export`, audited) as CSV and JSON Lines, with a manifest and digests in the style of evidence exports, suitable for finance review and accounting import. They are never part of audit-period evidence packages, because they contain pay.
- Fuller reporting comes in M19: cost centers, departments, budgets, capitalization schedules, fiscal calendars and dashboards.

### As built (M17.5)

- **Computed, no migration.** A closed month reconciles its frozen lines and lists the adjustments later closes posted to it; an open month is calculated from today's records.
- **Two views of the same lines.** By person, and by work: project and epic, or project with no epic, or the category for time with no project. Each line falls in exactly one group of each view, so both sum to the month's total. The response carries the difference per measure (lines, hours, amount, CapEx, OpEx, provisional, unpriced hours), which is zero; the page says so, or asks for it to be reported.
- **Not settled:** provisional amounts and unpriced hours in each group; timesheet periods not approved (left out); periods with time missing (M16.5); timesheets waiting for approval.
- **Drill-down:** each group lists its line keys; each line carries its timesheet line and version, rate, exchange rate, classification and policy version ids.
- **Exports** (`costs:export`, finance only): a zip with `README.txt`, `lines.csv` and `lines.jsonl`, `by_person.csv`, `by_work.csv`, `adjustments.csv` and `adjustments.jsonl`, `approvals.csv` (the decisions on each timesheet behind the lines), `manifest.json` (`finance-manifest/v1`, export `finance-export/v1`: each file's SHA-256, bytes and rows, the totals and the difference) and `SHA256SUMS`. Audited as `costs.exported` with the month, export id, line count and the zip's SHA-256. Never part of evidence packages.
- Reading the reconciliation is audited as `costs.viewed` with the month.
- **The Reconciliation page** (Finance in the sidebar) shows both views side by side, the open items, a group's lines, and the download.

| Endpoint | Needs | Notes |
|---|---|---|
| `GET /api/v1/finance/reconciliation` | `costs:read` | `month` (`YYYY-MM`): totals, both views, the difference, lines, adjustments, outstanding and missing periods, timesheets waiting |
| `GET /api/v1/finance/exports` | `costs:export` | `month`: the zip |

## Acceptance (M17.6)

The requirements' workflow, as an automated test:

1. A developer records project time, and engineering approves it.
2. Finance approves the CapEx/OpEx allocation.
3. Baluarte calculates costs using effective rates, including a contractor in another currency.
4. A monthly report reconciles totals by developer and by project and epic.
5. Finance closes the month.
6. A later correction is posted as a traceable adjustment.
7. The closed month's figures are reproduced unchanged from the export.

### As built (M17.6)

`backend/tests/test_labor_cost_acceptance.py` runs the workflow through the API:

- **Time.** A developer's approved week (2 h on an issue under an epic, 1 h on another project, 30 minutes in a meeting) and a contractor's 4 h on the same issue, approved by the engineering lead.
- **Classification.** Engineering proposes, and finance approves against a policy version: the epic as CapEx, the other project as OpEx, and meetings as always OpEx.
- **Costs.** The developer is priced at 100 USD loaded 1.2, and the contractor at 80 EUR converted at 1.10. Every line is actual. CapEx is 592 and OpEx is 180.
- **Reconciliation.** By person (420 and 352) and by project and epic (592, 120 and 60) both sum to 772, with a zero difference.
- **Close.** Finance closes the month and exports it.
- **Correction.** After the close, the developer corrects the timesheet (1 h becomes 3 h on the OpEx project), and engineering approves the new version. The closed month is unchanged. One `changed` adjustment of 240 OpEx waits, and closing the next month posts it with the new timesheet version and the frozen line it adjusts.
- **Reproduced.** A second export of the closed month has the same lines, views and totals as the first, with the adjustment beside them.
