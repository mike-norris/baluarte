# Our controls

Roadmap M27.3. Decided in [ADR-0030](architecture/ADR-0030-compliance-officer-platform.md).

An organization keeps its own control catalogue in Baluarte: its own control IDs and names, an owner and how often each control is checked. **Our controls** (`/own-controls`) lists them with their status. The built-in SOC 2, ISO 27001 and NIST 800-53 catalogue stays as it is ([CONTROL_MAPPING.md](CONTROL_MAPPING.md)); the organization's controls sit beside it.

| Step | Delivers | Status |
|---|---|---|
| M27.3a | Own controls: versions, the rules that decide them, the framework crosswalk, status, and review of what counts as met | Done |
| M27.3b | Import from a spreadsheet | Planned |
| M27.3c | Posture, assessments, evidence gaps, reports and exports read by the organization's own IDs | Planned |

## What a control says

- **ID** (`key`): the organization's own, such as `AC-01`, up to 64 characters. It never changes; a different ID is a different control.
- **Name**, **description**, **owner** and how often it is **checked** (`continuous`, `weekly`, `monthly`, `quarterly`, `semiannual`, `annual`).
- **Rules** (`rule_types`): the baseline rule types whose results decide whether it is met.
- **Framework controls** (`framework_controls`): the SOC 2, ISO 27001 and NIST 800-53 controls it maps to. This is a crosswalk for reports and exports; it never changes whether the control is met.
- **Met elsewhere or out of scope** (`status_kind`): `manual`, met outside Baluarte, with where the evidence is (`evidence_ref`); or `not_applicable`. Both need a review date at most 365 days ahead, after which they stop counting until renewed.
- **Retired**: a retired control leaves the list; its history stays.

## Status

A control's status comes from the results of its rule types in the latest successful evaluation run, exactly as a framework control's does ([CONTROL_MAPPING.md](CONTROL_MAPPING.md#status)): `met` when every result passes or is excepted, `not_met` when one fails, `unknown`, `no_results`, `not_covered` without rules, and `manual`, `not_applicable` or `review_overdue` from its record. A failure outranks `manual`.

## Versions and review

Every change adds a version (`own_control_version`); nothing is overwritten, and a trigger keeps versions append-only. The version in force is the latest active one; the one before it becomes `superseded`.

- **What counts as met** (rule types, the met-elsewhere or out-of-scope record, retiring): a change needs a justification of 20 to 2,000 characters. While review is required (the `governance` setting, as for baseline and mapping changes) it waits as `proposed` until someone other than its proposer approves or rejects it. Without required review it takes effect at once as `self_approved`.
- **Everything else** (name, description, owner, frequency, framework controls) takes effect at once.
- A new control whose rules need review is added as version 1 without them, so it is listed at once as not covered, and version 2 with its rules waits for review.
- While a version waits, the control cannot be changed again; decide the waiting version first. Approval checks the version again, so a review date that has passed is refused.

Audited as `own_control.changed`, `own_control.approved` and `own_control.rejected`, with what the version says.

## API

| Endpoint | Needs | Does |
|---|---|---|
| `GET /api/v1/own-controls` | `findings:read` | Each control with its version in force, a version waiting for review, status and counts; `as_of` reads them as they stood then. |
| `GET /api/v1/own-controls/{id}` | `findings:read` | One control with the results of its rules and every version, newest first. |
| `POST /api/v1/own-controls` | `policy:write` | Adds a control: `key` and its fields. 409 `key_taken` when the ID is used. |
| `POST /api/v1/own-controls/{id}/versions` | `policy:write` | The whole control as it should read. 409 `pending` while a version waits, `unchanged` when nothing changed. |
| `POST /api/v1/own-controls/versions/{id}/approve` | `policy:write` | `{}` or `{"note": ...}`; someone other than the proposer. |
| `POST /api/v1/own-controls/versions/{id}/reject` | `policy:write` | `{"note": ...}`, required. |

A conflict is 409 with `{code, message, reasons: [{code, message}]}`: `key_taken`, `rule_type_unknown`, `framework_control_unknown`, `justification_required`, `evidence_ref_required`, `review_by_required`, `review_by_past`, `review_by_too_far`, `pending`, `unchanged` or `retired`, or `not_proposed` when the version was already decided. Deciding your own version is 403 with code `own_change`.

## Sandbox

The sandbox's organization has three controls: two decided by rules and mapped to SOC 2 and ISO 27001, and one met outside Baluarte with a review date.
