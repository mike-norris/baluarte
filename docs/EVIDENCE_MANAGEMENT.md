# Assessments and evidence management

Roadmap M15. Decided in [ADR-0018](architecture/ADR-0018-assessments-and-evidence.md).

Baluarte already collects evidence from the providers (observations, change evidence, captured issue evidence) and judges it with rules mapped to controls ([CONTROL_MAPPING.md](CONTROL_MAPPING.md)). An auditor also needs what Baluarte cannot collect: a person's conclusion about a control for a period, the documents and screenshots behind it, and a clear account of what evidence is missing or out of date. M15 adds those, and gives findings owners and deadlines.

Automated results and human assessments stay separate. A rule result says what Baluarte observed; an assessment says what a person concluded, citing that result among other evidence. Neither overwrites the other.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M15.1 | Framework versions as data: each framework edition a row, its controls rows, the mapping and every record pinned to a version; catalogue text limited to what its licence allows (migration `0050`) | Done |
| M15.2 | Evidence items: uploaded files (stored in the database, 25 MB each, by SHA-256) and external references, with owner, control links, review status, freshness, retention and access (migration `0051`) | Done |
| M15.3 | Control assessments: an assessor's conclusion for a control and period, citing uploaded and collected evidence, approved by a separate reviewer before it counts (migration `0052`) | Done |
| M15.4 | Evidence gaps: missing, stale, inaccessible and incomplete evidence per control and period, on a page and through the API | Done |
| M15.5a | Finding owners and deadlines: per-severity defaults, editable with a reason, overdue shown and notified to the channels and each owner (migration `0053`) | Done |
| M15.5b | Exceptions reassessed before they expire: a reassessment is a new request citing the old exception, approved afresh, which replaces it without a gap; approved exceptions ending soon notified to the channels, the requester and the approver (migration `0054`) | Done |
| M15.6 | Exports and acceptance: assessments and evidence items in the evidence package and the register export, files verified offline by checksum; a control assessed by a person with uploaded and collected evidence, exported and verified | Done |

## Framework versions (M15.1)

- `framework_version`: framework ID, version label (for example `2022`), edition text, publisher, licence note, and whether the catalogue may carry the control text (`text_redistributable`). The current editions (SOC 2 TSC 2017 with 2022 points of focus, ISO/IEC 27001:2022 Annex A, NIST SP 800-53 Rev. 5 moderate) are seeded from the built-in catalogue.
- `framework_control`: per version, the control ID, area and title. Titles stay Baluarte's paraphrases unless the version allows redistribution (NIST, as a US government work). An organization may add its own description of a control for its own use; that text is marked `organization` and never ships in the built-in catalogue.
- The mapping in force, assessments, evidence links and exports record the framework version they refer to. A new version is added beside the old one, never in place of it; records against the old version keep pointing at it.

As built (M15.1):

| Framework | Version | Publisher's text may be carried |
|---|---|---|
| `soc2` | `2017-r2022` | No (AICPA copyright) |
| `iso27001` | `2022` | No (ISO copyright) |
| `nist_800_53_moderate` | `rev5-moderate` | Yes (a US government work), though titles are still Baluarte's paraphrases |

- `control_mapping_change` and `issue_control_mapping` carry `framework_version_id`; rows made before migration `0050` take the seeded version of their framework, and a trigger keeps it fixed. Mapping changes in the API and issue mappings in the register export (`issue_controls.csv`, and the manifest's controls) show `framework_version`.
- Catalogue rows never change except which version is current, and are never deleted (triggers). A test keeps the seeded rows equal to the built-in catalogue (`baluarte.controls.catalogue`).
- An organization's description of a control is a `framework_control_description` row per workspace: each one kept, the latest in force, an empty one clearing it, audited as `framework_control.described` or `framework_control.description_cleared`. The control page shows it under **In our words**; those with `policy:write` edit it.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/frameworks` | `findings:read` | Every framework version with its edition, publisher, licence note, `text_redistributable`, `current` and number of controls |
| `GET /api/v1/frameworks/{framework}/{version}` | `findings:read` | One version and its controls (`items`), each with the organization's description in force or null; 404 for an unknown version |
| `GET /api/v1/framework-controls?framework=&q=&limit=` | `findings:read` | For control pickers: controls of the framework's current version whose ID or title contains `q`, in catalogue order (default 20, at most 100) |
| `PUT /api/v1/frameworks/{framework}/{version}/controls/{control_id}/description` | `policy:write` + CSRF | Body `{description}`, at most 4,000 characters; empty clears it. 404 for an unknown version or control |

`GET /api/v1/controls/{framework}/{control_id}` adds `framework_version` (the current version) and `description`.

## Evidence items (M15.2)

- An **evidence item** is either an uploaded file or an external reference (a URL to a document system or ticket), with a title, description, owner, the controls and framework version it supports, the period it covers, and `valid_until` (its freshness).
- **Uploads** go to the existing `captured_file` store: once per SHA-256, at most 25 MB, a content-type allowlist (PDF, PNG, JPEG, plain text, CSV, JSON, Office documents), checked by content rather than by name. Files are served for download only, never inline, with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`. The database backups, off-site copies and restore tests cover them.
- **References** record the URL, who added it and, when Baluarte can reach it, the last check (status, time and the SHA-256 of what was fetched). A reference Baluarte cannot reach is `inaccessible`, not assumed fine. Checks are optional and off for hosts not allowed by the deployment.
- **Review status:** `draft` → `submitted` → `accepted` or `rejected`, reviewed by someone other than the person who added it. An accepted item never changes; a correction is a new item that supersedes it.
- **Retention:** evidence follows `evidence_retention_days` ([COMPLIANCE.md](COMPLIANCE.md)); an item cited by an approved assessment is kept while the assessment is. Files are removed only by the retention job, recorded in the audit log.
- **Access:** reading needs `evidence:read`; adding, `evidence:manage` (analysts, auditors, admins); reviewing, `evidence:review` (auditors, admins). An item may be marked restricted, visible only to those with `evidence:review`.

As built (M15.2):

- **Evidence, Evidence items** lists items newest first with their state and freshness; opening one shows its controls, file or link, last check and review. Those with `evidence:manage` add items there and upload, submit or delete their own drafts; reviewers accept, or reject with a note.
- `evidence_item` holds the item and `evidence_item_control` the controls it supports, each pinned to its framework version ([framework versions](#framework-versions-m151)). Triggers let a draft change or be deleted, a submitted item only be accepted or rejected, and a decided item change only in its link check and, through retention, lose its file. Control links change only while the item is a draft.
- **Uploads** are sent as the raw request body (`Content-Type: application/octet-stream`, the name in `filename`); nginx allows 26 MiB on that path only and the API refuses more than 25 MiB (413). The type is judged from the content: `%PDF-`, the PNG and JPEG signatures, an Office Open XML package whose parts match its `.docx`, `.xlsx` or `.pptx` name, or UTF-8 text without NUL bytes named `.txt`, `.md`, `.log`, `.csv` or `.json` (JSON must parse). Anything else, HTML included, is refused (422 `file_type`).
- **Link checks** run only when `BALUARTE_EVIDENCE_CHECK_HOSTS` (Compose; `evidence.checkHosts` in the chart) lists the link's host and the link is https. A check fetches once with a 10-second timeout and no redirects, and records `reachable` (2xx) or `unreachable`, the HTTP status and the SHA-256 of the body (up to 25 MiB). Decided items keep recording checks.
- **Retention** (the daily `retention.expire` job) removes the file of an accepted or rejected item whose evidence ended before the evidence period (`valid_until`, else the end of its period, else the day it was added); the item keeps `removed_sha256` and `file_removed_at`. The stored file is deleted only through `baluarte_expire_captured_file`, a SECURITY DEFINER function that refuses while any item or collected observation still cites it. Counts are in the `retention.expired` audit event (`evidence_item_file`, `captured_file`). Since M15.3, an item's file is kept while an assessment still in force cites it.
- **Own controls** (M27.3): an item can also support the organization's own controls ([OWN_CONTROLS.md](OWN_CONTROLS.md)), in `evidence_item_own_control` with the control's version in force when it was linked; a link kept through later edits of the draft keeps that version. Retired controls take no new evidence. These links too change only while the item is a draft, and either kind of control lets it be submitted.
- Audit events: `evidence_item.added`, `edited`, `file_attached`, `deleted`, `submitted`, `accepted`, `rejected` and `checked`.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/evidence-items` | `evidence:read` | Newest first, at most 500; `state`, `control` (`framework:control_id`, any version) and `own_control` (an own control ID: items linked to it or to a framework control it maps to, any version) filters; restricted items only for reviewers and whoever added them. `checks_enabled` says whether any host may be checked |
| `GET /api/v1/evidence-items/{id}` | `evidence:read` | One item; 404 when restricted from the caller |
| `POST /api/v1/evidence-items` | `evidence:manage` + CSRF | Body `{kind, title, description?, owner_user_id?, period_start?, period_end?, valid_until?, restricted?, controls: [{framework, control_id, version?}], own_controls: [ID]?, url?, supersedes_id?}`. 201 with a draft; 422 for an unknown control, an unknown (`unknown_own_control`) or retired (`retired_own_control`) own control, or a bad address; 409 when `supersedes_id` is not accepted |
| `PUT /api/v1/evidence-items/{id}` | `evidence:manage` + CSRF | Replace a draft's fields and controls; only whoever added it (403), only a draft (409) |
| `PUT /api/v1/evidence-items/{id}/file?filename=` | `evidence:manage` + CSRF | The raw file; 413 over 25 MiB, 422 empty or not an allowed type |
| `GET /api/v1/evidence-items/{id}/file` | `evidence:read` | Always `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` and `Digest: sha-256=` |
| `DELETE /api/v1/evidence-items/{id}` | `evidence:manage` + CSRF | A draft, by whoever added it. 204 |
| `POST /api/v1/evidence-items/{id}/submit` | `evidence:manage` + CSRF | Needs the file (file items) and at least one control, framework or own |
| `POST /api/v1/evidence-items/{id}/accept`, `/reject` | `evidence:review` + CSRF | Body `{note?}`; a rejection needs the note. 403 for one's own outside development mode |
| `POST /api/v1/evidence-items/{id}/check` | `evidence:manage` + CSRF | 409 `check_not_allowed` unless https and an allowed host |

## Evidence snapshots (M27.5)

For anything Baluarte collects, a **snapshot** is the preferred evidence: a PDF of a project's or repository's settings exactly as the provider's API last reported them ([ADR-0030](architecture/ADR-0030-compliance-officer-platform.md)).

- In **Evidence, Evidence items**, choose **A snapshot of a project's settings**, pick the project, and give a title, controls and **Fresh until** as for any item. **Save snapshot as draft** stores the PDF on a draft file item; from there it is submitted and reviewed like any other.
- The PDF lists each setting read (the project itself, branch protection, approval rules, members, access tokens, two-factor settings of its groups, security policies, security features, release protections and labels, whichever have been read) with when it was read, its status and the SHA-256 digest of what was read, then prints each one as read. Activity (changes, issues, time) is not a setting and is left out. Failed reads are skipped while an older good read exists. A payload over 2,000 lines is cut in print; its digest still covers all of it. The same snapshot always gives the same bytes, and a sandbox snapshot says it is fictional.
- `evidence_capture` records how the item's file was made: the method (`snapshot`), the project, when, and each observation's ID, source, endpoint, read time, status and digest, so a reviewer can trace every section back to the stored observation. It is written with the draft, never changed, and removed only with a draft (a trigger). A snapshot's file can't be replaced (409 `captured`).
- The item shows **How it was made**: a snapshot of the project's settings, when, and from how many reads.

| Method and path | Permission | Notes |
|---|---|---|
| `POST /api/v1/evidence-items/snapshots` | `evidence:manage` + CSRF | The fields of `POST /api/v1/evidence-items` without `kind`, `url` and `supersedes_id`, plus `gitlab_id`, the project's provider ID in the current connection. 201 with a draft file item whose `capture` describes the snapshot; 404 for an unknown project; 422 `nothing_read` when nothing has been read for it yet |

Every evidence item now has `capture` (null unless Baluarte made its file): `method`, `subject`, `page_url`, `captured_at` and `sources`.

### Page capture (M27.5)

For what no API shows, a person can capture one frame of a page they have open in another browser tab ([ADR-0030](architecture/ADR-0030-compliance-officer-platform.md)). Baluarte never signs in to provider web pages itself, and there is no browser extension.

- Choose **A picture of a browser tab** when adding an item, or open any draft file item of your own without a file. **Choose a tab to capture** uses the browser's own screen sharing: the browser asks which tab to share, Baluarte draws one frame and stops sharing at once. Then confirm the page's address (and its title, which Chrome fills in) and tick that the picture shows that page. **Save capture** stores the frame as a PNG.
- Baluarte can't prove the address: it is recorded as the person confirmed it. A capture shows one moment, so for a setting Baluarte reads, a snapshot is stronger. The item says so under **How it was made**. A capture can still support a control on its own, reviewed like any other item.
- `evidence_capture` holds `method = 'page'`, the title (or the address's host when there is none), the address and when; the audit log records `evidence_item.page_captured` with the address and the image's SHA-256. The file can't be replaced afterwards (409 `captured`).
- Offered only where the browser can share a tab (desktop browsers; not phones). The `Permissions-Policy` header allows `display-capture` for Baluarte's own pages only, and nginx allows 26 MiB on the capture path, like file uploads.

| Method and path | Permission | Notes |
|---|---|---|
| `PUT /api/v1/evidence-items/{id}/capture?page_url=&page_title=` | `evidence:manage` + CSRF | The raw PNG (`Content-Type: application/octet-stream`) for a draft file item, by whoever added it (403). 413 over 25 MiB; 422 `file_type` when not a PNG, `page_url` when not an http or https address; 409 `captured` when the item already holds a capture or snapshot |

## Control assessments (M15.3)

- An **assessment** names a framework version, a control, a period, the assessor and a conclusion: `effective`, `partially_effective`, `not_effective` or `not_tested`, with a narrative of what was tested and how.
- It cites **evidence**: accepted evidence items, and collected evidence by reference (the control's automated status from an evaluation run, observations, change evidence, captured issue evidence, change sets), each with a rationale. Collected evidence is cited by its stored ID and digest, so the export can prove it is unchanged.
- A **reviewer**, someone other than the assessor, approves or rejects it; only an approved assessment counts. Development mode lets the assessor review their own, and records that.
- Approved assessments never change. A later assessment of the same control and period supersedes the earlier one, and both stay in the record.
- Permissions: `assessments:write` (analysts, auditors, admins) and `assessments:review` (auditors, admins).
- The control's page shows the automated status and the latest approved assessment side by side; they may disagree, and the disagreement is shown, not reconciled.

As built (M15.3):

- **Evidence, Assessments** lists assessments newest first; opening one shows its narrative, citations and review. Those with `assessments:write` start one there, cite evidence, and submit or delete their own drafts; reviewers approve, or reject with a note.
- `control_assessment` holds the assessment, pinned to the framework version's control ([framework versions](#framework-versions-m151)); `assessment_citation` holds what it cites. Triggers let a draft change or be deleted, a submitted assessment only be approved or rejected, and a decided one never change; citations are added or removed only while the assessment is a draft.
- A **citation** is one of: an accepted `evidence_item`, an `observation`, a `change_record` (a change on a default branch), a template `change_set`, or `control_status`, the control's automated status taken when cited (status, evaluation run and counts, stored as a snapshot). Its `digest` is the item's file SHA-256 (or the link's last check), the observation's payload digest (for a change, its observation's), the change set's digest, or the SHA-256 of the snapshot. Restricted evidence items can be cited only by those who may read them.
- Submitting needs at least one citation. `supersedes_id` names an approved assessment of the same control and version; it counts as superseded once the later one is approved, and an assessment is superseded at most once.
- **Retention** keeps any observation or change an assessment cites, and the file of an evidence item cited by an assessment still in force: a draft, a submitted one, or an approved one not yet superseded.
- The control page's **Assessed by a person** card shows the latest approved assessment in any version that no other supersedes, with `disagrees` when it says effective while the automated status is not met, or not effective while met.
- **Own controls** (M27.3): an assessment can be of one of the organization's own controls instead ([OWN_CONTROLS.md](OWN_CONTROLS.md)), with the control's version in force when it began (`own_control_id`, `own_control_version_id`, migration 0082; exactly one of a framework control or an own control). Citing the automated status records the own control's status from its rules and its version. The review queue lists them by the control's ID. Retired controls are not assessed; a later assessment of the same own control can supersede an approved one.
- Audit events: `control_assessment.created`, `edited`, `deleted`, `cited`, `uncited`, `submitted`, `approved` and `rejected`.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/assessments` | `evidence:read` | Newest first, at most 500, with citations; `state`, `control` (`framework:control_id`, any version) and `own_control` (an own control ID) filters. Each has `control` (a framework control) or `own_control` (`{key, version, name}`); the other is null |
| `GET /api/v1/assessments/{id}` | `evidence:read` | One assessment |
| `POST /api/v1/assessments` | `assessments:write` + CSRF | Body `{framework, control_id, version?, period_start, period_end, conclusion, narrative, supersedes_id?}`, or `own_control` (an ID) instead of `framework` and `control_id`; 201 with a draft; 422 for an unknown control, an unknown (`unknown_own_control`) or retired (`retired_own_control`) own control, both or neither, or a bad period; 409 for a `supersedes_id` that is not approved, of another control, or already superseded |
| `PUT /api/v1/assessments/{id}` | `assessments:write` + CSRF | Replace a draft's period, conclusion and narrative; only the assessor (403), only a draft (409) |
| `DELETE /api/v1/assessments/{id}` | `assessments:write` + CSRF | A draft, by its assessor; its citations go with it. 204 |
| `POST /api/v1/assessments/{id}/citations` | `assessments:write` + CSRF | Body `{kind, target_id?, rationale}`; `target_id` for every kind but `control_status`. 409 `not_accepted` for an evidence item not accepted |
| `DELETE /api/v1/assessments/{id}/citations/{citation_id}` | `assessments:write` + CSRF | Only on a draft, by its assessor |
| `POST /api/v1/assessments/{id}/submit` | `assessments:write` + CSRF | 409 `no_evidence` without a citation |
| `POST /api/v1/assessments/{id}/approve`, `/reject` | `assessments:review` + CSRF | Body `{note?}`; a rejection needs the note. 403 for one's own outside development mode |

`GET /api/v1/controls/{framework}/{control_id}` adds `assessment`: the latest approved assessment's ID, framework version, conclusion, period, assessor, reviewer and `disagrees`, or null.

## Evidence gaps (M15.4)

For a framework version and period, each control in scope is reported with:

| Gap | Meaning |
|---|---|
| `missing` | No accepted evidence item and no collected evidence for the period |
| `stale` | Every accepted item's `valid_until` is before the end of the period, or collected evidence is older than its freshness window |
| `inaccessible` | A cited reference failed its last check, or a cited file is gone (removed by retention) |
| `incomplete` | An assessment cites draft or rejected items, has no evidence, or the period has no approved assessment |

As built (M15.4):

- **Evidence, Evidence gaps** shows, for a framework and a period (the last full quarter by default), a count per gap and each control with its gaps, why each applies, its accepted and fresh items, its collected results and its approved assessment. It lists controls with a gap unless asked for all. Nothing is stored; the report is worked out from the records as they stand.
- An evidence item counts when it is accepted, not superseded, and its own period overlaps the one asked for (an item without a period counts for any); items count for a control by its ID in any version of the framework. An assessment counts when it is of a control in the version asked for, its period overlaps, and it is in force (not rejected, not superseded by an approved one).
- **Collected evidence** is the control's results in the evaluation run in force at the end of the period. It is stale when that run finished more than two collection intervals (a day when collection is not scheduled) before the end of the period, or before now if the period has not ended.
- `missing`: no item and no collected result. `stale`: every item's `valid_until` is before the end of the period, or the collected evidence is stale. `inaccessible`: an assessment in force cites a link whose last check failed, or a file retention removed. `incomplete`: no approved assessment covers the period, or one in force cites nothing. Since only accepted items can be cited (M15.3), a citation of a draft or rejected item cannot occur.
- Controls the organization decided are not applicable are listed without gaps.
- **Our controls** (M27.3) reads the organization's own controls instead, as they read now: an item counts for one when it is linked to it or to a framework control it maps to, and its collected results are those of its rules ([own controls](OWN_CONTROLS.md#evidence-gaps-exports-and-the-auditor-report)).

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/evidence-gaps?framework=&period_start=&period_end=&version=` | `evidence:read` | The current framework version unless `version` is given; `framework=own` for the organization's own controls (`version` empty). Returns `summary` (controls per gap), the evaluation run and when it finished, and per control `gaps`, `reasons`, `accepted_items`, `fresh_items`, `collected_results`, `assessment_id` and `conclusion`, and for an own control `maps_to` and `own_id`. 422 for a period that ends before it starts or is longer than three years, or an unknown version |

## Finding owners and deadlines (M15.5)

- A finding gets an **owner** (a user) and a **deadline**. When a finding opens, its deadline comes from workspace defaults per severity (critical 7 days, high 30, medium 90, low 180; editable in Settings).
- An owner, or someone with `findings:manage` (admins, managers for their groups), may change the owner or deadline with a reason. Each change is audited, and the history stays with the finding.
- Overdue findings are shown in the findings list, the dashboard and the manager space, and notify the owner and the configured channels ([NOTIFICATIONS.md](NOTIFICATIONS.md)) once when they become overdue.
As built (M15.5a):

- `finding` gains `owner_user_id`, `opened_at` (when it last opened), `due_on` (the last day to fix it), `due_source` (`default` or `person`) and `overdue_notified_on`. Migration `0053` gives every finding not resolved the default deadline from when it was first seen; a finding reopened before then counts from its first sighting.
- The defaults are a deployment setting (`finding_deadlines`, Settings, **Finding deadlines**; `settings:manage`), not per workspace, like the other settings. Each is 1 to 730 days. New values apply to deadlines set from then on.
- A finding that opens or reopens gets the default from that day (UTC); its owner stays. While the deadline is still the default, a change of severity moves it to the new severity's default from the same day; a deadline a person set stays.
- The owner, administrators, and managers whose groups hold the project ([MANAGER_SPACE.md](MANAGER_SPACE.md)) may change the owner (or clear it) and the deadline (today to 730 days ahead) of a finding that is not resolved, with a reason of up to 2,000 characters. Each change is a `finding_assignment` row, which never changes (trigger), and the audit event `finding.assigned`. The permission is `findings:manage` (administrators and managers); a finding's owner needs only `findings:read`.
- **Overdue** means the finding reads as open (an excepted one whose exception ended counts) and its deadline is before today (UTC). The findings list has **Owner** and **Due** columns and filters by deadline and owner; the finding page shows the owner and deadline, changes them and lists past changes; the Dashboard counts overdue findings among the open ones; each manager overview row has `findings_overdue`. Owners and deadlines have no history before now: with `as_of` they read null and the filters are refused.
- The daily **Overdue findings** notification lists the findings that passed their deadline since their last notice ([NOTIFICATIONS.md](NOTIFICATIONS.md)); each owner is also emailed theirs unless that is turned off.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /api/v1/findings?overdue=&owner=` | `findings:read` | `overdue=true` or `false`; `owner` is `me`, `none` or a user ID. Each finding has `owner` (`id`, `name`), `due_on`, `due_source` and `overdue` |
| `GET /api/v1/findings/{id}` | `findings:read` | Adds `can_assign`: whether the caller may change the owner or deadline |
| `PUT /api/v1/findings/{id}/assignment` | the owner, or `findings:manage` + CSRF | Body `owner_user_id` (null clears it), `due_on`, or both, and `reason`; a field left out is kept. 403 for anyone else, 409 `resolved` or `unchanged`, 422 for a deadline out of range or an unknown user. Audited as `finding.assigned` |
| `GET /api/v1/findings/{id}/assignments` | `findings:read` | Each change, newest first: previous and new owner and deadline, reason, who and when |
| `GET /api/v1/finding-owners` | `findings:read` | The people a finding can be given to: ID and name, never an email address |
| `GET`, `PUT /api/v1/settings/finding-deadlines` | `settings:manage` (+ CSRF to change) | Days per severity (`critical`, `high`, `medium`, `low`), 1 to 730. Audited as `settings.finding_deadlines_updated` |

- **Exceptions are reassessed before they expire:** policy and template exceptions notify their requester and approvers a set number of days before expiry (default 14). Reassessing one is a new request that cites the old one and needs a fresh approval; nothing is extended silently.

As built (M15.5b):

- **Reassessment:** anyone with `exception:request` may ask for an approved exception in force to be reassessed: a new request for the same project and rule (or template setting), with its own justification and expiry (at most 365 days ahead), that cites the old one (`reassesses_id`) and is approved or rejected like any request, by someone other than its requester. One reassessment of an exception waits at a time, and no fresh request may be made beside it.
- **No gap, no overlap:** the old exception stays in force while the reassessment waits. Approving the reassessment ends the old one in the same transaction as **replaced** (a new state, `approved` -> `replaced`), and moves the policy exception's excepted findings to the new one, so they never read as open in between. Rejecting it leaves the old one to expire; it may be reassessed again. If the old one expires or is revoked first, approving the reassessment simply starts a new exception.
- **The database enforces it** (migration `0054`): `reassesses_id` never changes; `replaced` is reached only from `approved`, before `expires_at`, while a reassessment citing it waits; one in-force or fresh request per project and rule or setting, and one waiting reassessment per exception (partial unique indexes). Audited as `policy_exception.reassessment_requested` and `.replaced` (and the `template_exception.` equivalents).
- **Notice:** the daily **Exceptions ending soon** notification ([NOTIFICATIONS.md](NOTIFICATIONS.md)) lists approved policy and template exceptions ending within the configured days (1 to 90, default 14), each once (`expiry_notified_at`), leaving out those whose reassessment already waits. With **Also email** on (the default), each exception's requester and approver are emailed theirs. A reassessment that replaces an exception is a new exception with its own notice.
- **Shown:** approved exceptions ending within 14 days read **ends soon** in the Exceptions list, on the exception's page and in the template exceptions table. The exception page has **Reassess**, and shows which exception a request reassesses and which reassessment waits for or replaced it; the template exceptions table has **Reassess** on each approved row.

| Method and path | Permission | Notes |
|---|---|---|
| `POST /api/v1/exceptions/{id}/reassess` | `exception:request` + CSRF | Body `justification` (10 to 4,000 characters) and `expires_at` (with a time zone, at most 365 days ahead). Returns the new request (201). 409 unless the exception is approved and in force with no reassessment waiting; 422 for an expiry out of range |
| `POST /api/v1/template-exceptions/{id}/reassess` | `exception:request` + CSRF | The same, for a template exception |
| `GET /api/v1/exceptions`, `GET /api/v1/exceptions/{id}` | `findings:read` | Each exception adds `expiring`, `reassesses_id` and `reassessment` (`id`, `state`: the request reassessing it that waits or was approved); `state` may be `replaced` |
| `GET /api/v1/template-exceptions` | `findings:read` | Each adds `reassesses_id` and `reassessment`; `state` may be `replaced` |

## Exports and acceptance (M15.6)

- The evidence package (format `baluarte.evidence-package/v3` and later) and the register export add `framework_versions.csv`, `assessments.csv`, `assessment_evidence.csv`, `evidence_items.csv` and the accepted files under `evidence/files/<sha256>`; restricted items are included only for those who may read them, and their absence is listed.
- `baluarte-verify-export` checks each file against its SHA-256, each citation against an included item or collected record, and that no assessment was reviewed by its assessor outside development mode.
- **Acceptance:** a control assessed by a person, citing an uploaded file and collected evidence, approved by a reviewer, exported and verified offline, with a stale item and a missing control reported as gaps.

As built (M15.6):

- **What goes in.** For the package's period (its first day to the last day before `to`) and its control, or its framework, or every control: approved assessments whose period overlaps it, including any later superseded (`superseded_by_id`); every citation of those; accepted evidence items whose own period overlaps it (an item without one counts for any), and every item an included assessment cites; and every framework edition (`framework_versions.csv`). The register export does the same for the controls it names, or for an issue scope the controls its issues are mapped to, and its audit period if any (none: every period). People appear as `user:<id>`; text passes through the export redactor.
- **Files.** Each included item's file is `evidence/files/<sha256>`, once however many items hold it, and listed in the manifest and `SHA256SUMS` like every file. A file retention removed is not there; the item keeps `removed_sha256`.
- **Restricted items** are included only when the requester may read them (`evidence:review`, or whoever added the item). The others are left out, listed by ID in the manifest's `withheld_items`, and any citation of one is `included` false with `absent_reason` `restricted`.
- **Citations.** `assessment_evidence.csv` gives each citation's kind, target, the digest fixed when it was cited and, for the automated status, the snapshot itself. The observation a citation rests on (directly, or through a change) is added to `observations.jsonl`. A cited change set is added to the package's `change_sets.csv`; the register export carries none, so such a citation there is `absent_reason` `change_set_not_exported`, its digest still naming the version cited.
- **Gaps.** A package naming a framework (with `framework` and `control_id`, or `report`) adds `evidence_gaps.csv`: every control of the framework's current version with its gaps for the period, as on the Evidence gaps page, and the counts by gap in the manifest.
- **Own controls** (M27.3). Assessments of the organization's own controls read `framework` `own`, the control's version and its ID; items list their own controls as `own/<version>:<ID>`. A scope by framework or control includes the own controls mapped to it. `evidence_gaps.csv` adds own controls (framework `own`, with `maps_to`) mapped to the package's framework, or every one when it names none, counted in the manifest's `own_evidence_gaps` ([own controls](OWN_CONTROLS.md#evidence-gaps-exports-and-the-auditor-report)).
- **Compensating controls** (M32.3). When an own control was a rule's compensating control at some point in the period, the package adds `compensating_controls.csv`: each link with whether it covered the rule at the period's end and how many results it compensated ([OWN_CONTROLS.md](OWN_CONTROLS.md#compensating-controls)).
- **Control reviews** (M28.4). When any review of an own control in scope overlaps the period, the package and the register export add `control_reviews.csv`: the control's ID, title and version, the period, the outcome and note, the evidence item IDs it cites (those items are included like an assessment's citations), who reviewed it, when, and whether it was late. Older packages without the file still verify. For own controls reviewed on a schedule, `evidence_gaps.csv` adds `reviews_due` (periods that ended in the period) and `reviews_missed`; a missed review is a `missing` gap ([CONTROL_REVIEWS.md](CONTROL_REVIEWS.md#in-audits)).
- **Manifest.** `evidence_management` (in `evidence_package`, or `register_export`): the counts, `withheld_items`, absent citations by reason and what each reason means, and the gap counts. Package format `baluarte.evidence-package/v3`, register export format `baluarte.register-export/v2`; the evidence manifest format is unchanged (`v7`).
- **Verifying.** `baluarte-verify-export` checks each `evidence/files/<sha256>` against its name and size, that every included item's file is present and every file held by an item; each included citation against what it cites (the item in `evidence_items.csv` and, for a file, its SHA-256; the observation in `observations.jsonl` and its `payload_digest`; the change set and its digest; the status snapshot against its digest), and each absent one against a known reason and, when restricted, the withheld list; and that every assessment has a reviewer who is not its assessor unless `development_review`. A reference whose last check differs from the digest cited is a warning: the linked document changed, which the export reports rather than hides.
- No migration and no new permission.

## Not in M15

- Object storage for evidence files (files stay in the database; revisit for files over 25 MB).
- Requests from auditors to the organization (a request list with due dates) and auditor portals.
- Importing licensed catalogue text in bulk; organizations add their own descriptions.
