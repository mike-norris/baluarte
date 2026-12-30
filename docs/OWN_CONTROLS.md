# Our controls

Roadmap M27.3. Decided in [ADR-0030](architecture/ADR-0030-compliance-officer-platform.md).

An organization keeps its own control catalogue in Baluarte: its own control IDs and names, an owner and how often each control is checked. **Our controls** (`/own-controls`) lists them with their status. The built-in SOC 2, ISO 27001 and NIST 800-53 catalogue stays as it is ([CONTROL_MAPPING.md](CONTROL_MAPPING.md)); the organization's controls sit beside it.

| Step | Delivers | Status |
|---|---|---|
| M27.3a | Own controls: versions, the rules that decide them, the framework crosswalk, status, and review of what counts as met | Done |
| M27.3b | Import from a spreadsheet | Done |
| M27.3c | Posture, assessments, evidence gaps, reports and exports read by the organization's own IDs | Done |

## What a control says

- **ID** (`key`): the organization's own, such as `AC-01`, up to 64 characters. It never changes; a different ID is a different control.
- **Name**, **description**, **owner** (a title or team) and how often it is **checked** (`continuous`, `weekly`, `monthly`, `quarterly`, `semiannual`, `annual`).
- **Accountable person** (`accountable_user_id`): someone with a Baluarte account, asked to review the control ([ADR-0031](architecture/ADR-0031-control-reviews.md)). A version reads back the person as `accountable` with their display name. An ID with no account is refused as `accountable_unknown`. They review the control on a schedule from its frequency ([CONTROL_REVIEWS.md](CONTROL_REVIEWS.md)).
- **Rules** (`rule_types`): the baseline rule types whose results decide whether it is met.
- **Framework controls** (`framework_controls`): the SOC 2, ISO 27001 and NIST 800-53 controls it maps to. This is a crosswalk for reports and exports; it never changes whether the control is met.
- **Met elsewhere or out of scope** (`status_kind`): `manual`, met outside Baluarte, with where the evidence is (`evidence_ref`); or `not_applicable`. Both need a review date at most 365 days ahead, after which they stop counting until renewed.
- **Retired**: a retired control leaves the list; its history stays.

## Status

A control's status comes from the results of its rule types in the latest successful evaluation run, exactly as a framework control's does ([CONTROL_MAPPING.md](CONTROL_MAPPING.md#status)): `met` when every result passes or is excepted, `not_met` when one fails, `unknown`, `no_results`, `not_covered` without rules, and `manual`, `not_applicable` or `review_overdue` from its record. A failure outranks `manual`.

## Compensating controls

Where a provider plan can't report a setting, its rule's result is `unsupported`, which an auditor reads as "not tested". One of your own controls can be that rule's **compensating control** (M32.3, [ADR-0035](architecture/ADR-0035-free-plan-gaps.md)). An example is a manual release review standing in for branch protection a free plan can't report.

- **Linking.** On a control's page, or a framework control's, a rule with unsupported results offers **Add compensating control**. Choose the control and say how it covers the rule (20 to 2,000 characters). Linking and ending need `policy:write`. A rule has at most one open link; the control's page lists every rule it compensates for, and **End link** ends one.
- **Coverage.** While the control is `met` (or `manual`, met elsewhere), isn't retired, and has no overdue scheduled review ([CONTROL_REVIEWS.md](CONTROL_REVIEWS.md)), the rule's unsupported results count as **compensated**: toward met, like a pass. They're always counted apart, never as the provider enforcing the setting. Otherwise they stay unknown, and the rule says why the control doesn't cover it.
- **No loops.** The compensating control's own status is judged without compensation, so two links can't prop each other up.
- **Record.** Links can be ended but never changed or deleted (a database trigger). Both steps are audited as `compensating_control.linked` and `compensating_control.ended`.
- **In audits.** The auditor report's Controls table adds a Compensated column, and evidence gaps judge controls the same way. An audit package adds `compensating_controls.csv` when a link was open during the period. Each row has the rule, the control, the justification, who linked and ended it, whether it covered the rule at the period's end and why not, and how many of the run's results it compensated.

## Versions and review

Every change adds a version (`own_control_version`); nothing is overwritten, and a trigger keeps versions append-only. The version in force is the latest active one; the one before it becomes `superseded`.

- **What counts as met** (rule types, the met-elsewhere or out-of-scope record, retiring): a change needs a justification of 20 to 2,000 characters. While review is required (the `governance` setting, as for baseline and mapping changes) it waits as `proposed` until someone other than its proposer approves or rejects it. Without required review it takes effect at once as `self_approved`.
- **Everything else** (name, description, owner, accountable person, frequency, framework controls) takes effect at once.
- A new control whose rules need review is added as version 1 without them, so it is listed at once as not covered, and version 2 with its rules waits for review.
- While a version waits, the control cannot be changed again; decide the waiting version first. Approval checks the version again, so a review date that has passed is refused.

Audited as `own_control.changed`, `own_control.approved` and `own_control.rejected`, with what the version says.

## Importing a spreadsheet

**Import a spreadsheet** on Our controls reads a CSV or Excel (.xlsx) file of at most 2 MiB and 1,000 rows: the first sheet, headings in the first row, one control per row. The file is read on the server and not stored; Excel dates come back as dates.

| Column | Also accepted as | Holds |
|---|---|---|
| ID | Control ID, Control, Key, Ref, Reference | The organization's own ID. Required. |
| Name | Title, Control name | Required for a new control. |
| Description | Details | |
| Owner | Control owner, Owner title, Owner team | A title or team. |
| Accountable person | Accountable, Reviewer, Control reviewer | The display name of someone with a Baluarte account, matched without regard to case. A name no account has, or one that two accounts share, is a problem on that row. |
| Frequency | How often, Cadence, Review frequency | Continuously, Weekly, Monthly, Quarterly, Twice a year (semi-annual), Yearly (annual). |
| Rules | Rule types, Baseline rules | Rule names as shown in Baluarte ("Changes reviewed") or rule types, separated by `;`. |
| Framework controls | Frameworks, Mapping, Maps to, Crosswalk | Such as `SOC 2 CC8.1; ISO 27001 A.8.32; NIST 800-53 AC-2`; a bare `CC8.1`, `A.8.32` or `AC-2` is read by its shape. |
| How it is met | Met by | By rules (the default), Met outside Baluarte, or Not applicable. |
| Evidence | Evidence location | Where the evidence is, for a control met outside Baluarte. |
| Review by | Review date, Next review | A date like 2027-06-30, for a control met outside Baluarte or not applicable. |
| Retired | | Yes or No. |

- A row with a new ID adds a control; a row with an existing ID adds a version, and a row that says what the version in force says is left alone. For an existing control, a column left out of the file or an empty cell keeps what the control says now, and `None` (or `-`) clears it; a new control takes the defaults for empty cells. Controls not in the file are untouched.
- Before importing, the dialog shows what each row would do (a dry run) and every problem: unreadable values, an ID on more than one row, unknown framework controls, a control with a version waiting for review. Nothing is imported while any row has a problem.
- One justification covers every row that changes what counts as met, and those versions wait for review the same way as one changed by hand. The import is one transaction: all rows or none.

## API

| Endpoint | Needs | Does |
|---|---|---|
| `GET /api/v1/own-controls` | `findings:read` | Each control with its version in force, a version waiting for review, status and counts; `as_of` reads them as they stood then. |
| `GET /api/v1/own-controls/{id}` | `findings:read` | One control with the results of its rules and every version, newest first. |
| `POST /api/v1/own-controls` | `policy:write` | Adds a control: `key` and its fields. 409 `key_taken` when the ID is used. |
| `POST /api/v1/own-controls/{id}/versions` | `policy:write` | The whole control as it should read. 409 `pending` while a version waits, `unchanged` when nothing changed. |
| `POST /api/v1/own-controls/import/read` | `policy:write` | The file as the body (`application/octet-stream`) with `filename`; returns `{rows}`, the first sheet as text. 413 over 2 MiB, 422 when unreadable. Stores nothing. |
| `POST /api/v1/own-controls/import` | `policy:write` | `{controls: [...], justification, dry_run}`, each control as for adding one. Returns each row's `action` (`add`, `change`, `unchanged`), `changes_met`, `state` and `reasons`. All or nothing: any reason is 409 `import_refused` with every row in `detail.rows`. |
| `POST /api/v1/own-controls/versions/{id}/approve` | `policy:write` | `{}` or `{"note": ...}`; someone other than the proposer. |
| `POST /api/v1/own-controls/versions/{id}/reject` | `policy:write` | `{"note": ...}`, required. |
| `POST /api/v1/own-controls/{id}/compensates` | `policy:write` | `{policy_name, rule_id, justification}`: makes the control the rule's compensating control. 201; 404 for an unknown control; 409 `refused` when the control is retired, the baseline or rule is unknown, or the rule already has an open link. |
| `POST /api/v1/compensating-controls/{id}/end` | `policy:write` | Ends a link. 409 `refused` when it already ended. |

A control's detail lists `compensates`, its links with open ones first. Counts carry `compensated` and `unsupported` (the unknown results the provider can't report), and each rule its `compensation`: the control's `key` and `name`, `covered`, and the `reason` when it doesn't cover the rule.

A conflict is 409 with `{code, message, reasons: [{code, message}]}`: `key_taken`, `rule_type_unknown`, `framework_control_unknown`, `justification_required`, `evidence_ref_required`, `review_by_required`, `review_by_past`, `review_by_too_far`, `pending`, `unchanged`, `retired` or, in an import, `key_repeated`, or `not_proposed` when the version was already decided. Deciding your own version is 403 with code `own_change`.

## Evidence

An evidence item can support own controls directly, recorded with the control's version in force when it was linked ([evidence items](EVIDENCE_MANAGEMENT.md#evidence-items-m152)). A control's page lists its evidence: items linked to it, and items linked to a framework control it maps to, in any framework version, shown as "via" that control. **Add evidence** there opens the evidence form with the control chosen. `GET /api/v1/evidence-items?own_control=ID` gives the same list.

## Assessments

An assessment can be of an own control, recorded with the control's version in force when it began ([control assessments](EVIDENCE_MANAGEMENT.md#control-assessments-m153)); it is reviewed by someone other than the assessor like any other. Citing the automated status records the control's status from its rules. A control's page lists its assessments, and **Assess this control** opens the assessment form with the control chosen. `GET /api/v1/assessments?own_control=ID` gives the same list.

## Evidence gaps, exports and the auditor report

- **Evidence gaps.** **Our controls** on the Evidence gaps page (`GET /api/v1/evidence-gaps?framework=own`) lists each control that is not retired, as it reads now, with the same four gaps as a framework control ([evidence gaps](EVIDENCE_MANAGEMENT.md#evidence-gaps-m154)). Its evidence is the accepted items linked to it and those linked to a framework control it maps to, in any framework version; its assessments are its own; its collected results are those of its rules in the evaluation run in force at the period's end. Each row gives the framework controls it maps to (`maps_to`) and links to the control's page, its evidence form and its assessment form.
- **Evidence packages.** A package carries approved assessments of own controls with `framework` `own`, the control's version as `framework_version` and its ID as `control_id`; an item's `controls` lists its own controls as `own/<version>:<ID>`. A package for one framework, or one of its controls, includes the own controls that map to it, and their items; a package without a framework includes every own control. `evidence_gaps.csv` adds a row per own control (framework `own`, with `maps_to`): those mapped to the package's framework, or every one, and the manifest's `evidence_management.own_evidence_gaps` counts them by gap.
- **Auditor report.** The PDF adds **Our controls** when some own controls map to its framework: each with its name, owner, status from its own rules in the report's evaluation run, the framework controls it maps to, and its pass and fail counts, and how many scheduled reviews were done and missed in the period. It reads the versions in force at the period's end, so the same evidence still gives the same report.
- **Control reviews** in gaps, packages and the report: [CONTROL_REVIEWS.md](CONTROL_REVIEWS.md#in-audits).

## Sandbox

The sandbox's organization has three controls: two decided by rules and mapped to SOC 2 and ISO 27001, and one met outside Baluarte with a review date. Alex Rivera is accountable for CM-01 and Morgan Lee for AC-03; no one is yet for HR-02. CM-01 and AC-03 were approved about nine months before the seed ran, with their past reviews: CM-01 missed its last quarter and AC-03's latest review reports a problem ([control reviews walk-through](SANDBOX.md#control-reviews-walk-through-m285)). The accepted access review also supports AC-03 directly; CM-01 reaches the change board minutes through SOC 2 CC8.1. An assessment of AC-03, partially effective, waits for review.
