# Audit evidence and export

## Evidence lifecycle

Collect -> normalize -> timestamp -> hash -> persist -> evaluate -> export. Preserve source provenance, collection errors, and policy version. Capture evidence when it exists; GitLab artifacts and audit events may be subject to retention and edition limits.

## Observations

Every discovery and capability detection records what it read as an `observation` row, in the same transaction as the inventory change it describes (BAL-026):

- **Payload:** only an allowlist of normalized fields, never the raw GitLab response, so URLs, tokens and unrelated fields are not stored.

  | Target | Source | Payload fields |
  |---|---|---|
  | Project | `GET /projects` (listing) or `GET /projects/:id` (reconciliation) | `gitlab_id`, `path_with_namespace`, `name`, `namespace_gitlab_id`, `namespace_kind`, `visibility`, `archived`, `default_branch` |
  | Group | `GET /groups` or `GET /groups/:id` | `gitlab_id`, `parent_gitlab_id`, `full_path`, `name`, `visibility`, `require_two_factor_authentication`, `two_factor_grace_period` |
  | Project | `GET /projects/:id/protected_branches`, `GET /projects/:id/approvals`, `GET /projects/:id/members/all`, `GET /projects/:id/access_tokens`, `GET /groups (two-factor settings of the project's groups)` | One observation per source, written by project discovery; fields in [GITLAB_INTEGRATION.md](GITLAB_INTEGRATION.md#access-controls) |
  | Instance | `capabilities` | `version`, `edition`, `tier`, `probes` (status, endpoint, HTTP status, detail of each probe), `token_user` (`username`, `is_admin`, `admin_access`) |

  Values are stored as Baluarte normalized them: an unrecognised visibility or namespace kind is null, exactly as in the inventory.
- **Provenance:** `source` (endpoint template), `source_ref` (API-relative path such as `/projects/42`), `collected_at` (database clock), `collection_run_id` and `collection_job_id`.
- **Digest:** `payload_digest` is the SHA-256 of the payload's canonical JSON (sorted keys, no insignificant whitespace, UTF-8), the same algorithm as `audit_event.details_digest`. The observation API returns `digest_valid` by recomputing it.
- **Could not observe:** a resource the reconciliation lookup could not read gets an observation with no payload, `collection_status` `forbidden` (401/403), `not_found` (404) or `failed` (any other error), and the safe client error. A failed capability detection is recorded the same way.
- **Growth:** a new row is written only when a target's `collection_status`, `payload_digest` or `error` differs from its latest observation. Unchanged data is not copied each run: the latest observation remains the evidence, and the resource's `last_seen_at` and the collection runs show it was confirmed since. Evaluations reference the observation they judged, which never changes (a trigger rejects `UPDATE`).
- **Retention:** observations older than the evidence period are deleted daily, except the newest of each target and source and any an evaluation (`observation_id` or `observation_ids`) or a recorded change still refers to ([OPERATIONS.md](OPERATIONS.md#retention)). `retention_until` is not used. A listing that fails part way records no per-resource observation; the failed collection run is the evidence.

Each stored evaluation names the observation it judged (`evaluation.observation_id`). A `pass` or `fail` is never stored without an `ok` observation whose payload holds the judged value; otherwise the result is `unknown` (see [DATA_MODEL.md](DATA_MODEL.md#evaluations-and-findings)).

Read them with `GET /api/v1/gitlab/projects/{gitlab_id}/observations`, `GET /api/v1/gitlab/groups/{gitlab_id}/observations` and `GET /api/v1/gitlab/instance/observations` (`evidence:read`).

### Settings timeline

Because a new observation is stored only when what was read changes, each successful read of a setting whose digest differs from the read before it is a change Baluarte saw (M32.2, [ADR-0035](architecture/ADR-0035-free-plan-gaps.md)). A project's page lists them under **Settings changes**, newest first, and `GET /api/v1/gitlab/projects/{gitlab_id}/settings-timeline` (`evidence:read`) returns up to 100.

- **What changed:** the settings are the ones an evidence snapshot covers: visibility, branch protection and restrictions, approvals, members and permissions, tokens, two-factor, security features, release protections and labels, on GitLab, GitHub and Bitbucket. Each change lists every value that was added, removed or changed by its path, with both observation IDs and digests.
- **When:** after `last_seen_at`, the last collection that still read the old value (a later collection of the same kind that stored nothing new counts; one whose read of the setting failed does not), and no later than `seen_at`, the read that saw the new value.
- **Narrowed by webhooks:** the repository's webhook deliveries received in that interval are listed with their event and time.
- **Who:** not known. GitHub's organization audit log needs Enterprise and Bitbucket Free has none (both probed in M32.1); on GitLab, audit events (Premium) record it. The page says so.
- **Findings:** a removed protection opens a finding through the baseline's rules at the evaluation after the collection that saw it, as any failing rule does; the timeline adds the interval, not a separate alert.

## Export

`POST /api/v1/evidence/exports` (BAL-027) exports scoped evidence as one JSON document (`"format": "json"`) or a ZIP of CSV files (`"format": "csv"`). It needs `evidence:export`, which admins and auditors have and analysts do not: an export is a bulk copy of inventory and evidence.

**Scope.** Every field narrows the export, and an empty scope is refused: `all: true` must be set to export everything, and cannot be combined with filters.

| Field | Selects |
|---|---|
| `group` | Projects in that group and all its subgroups (whole path segments, case-insensitive), and the collection errors of those groups. Must be in the inventory. |
| `projects` | Project GitLab IDs, at most 500. Each must be in the inventory. |
| `policy`, `rule` | Evaluations and findings of that policy name and rule ID. |
| `outcome` | Evaluations with that outcome, and findings whose latest outcome it is. |
| `finding_state` | Findings in that state, and the evaluations of their project, policy and rule. |
| `framework`, `control_id` | Together: evaluations, findings and exceptions of the rule types mapped to that control under the mapping in force ([CONTROL_MAPPING.md](CONTROL_MAPPING.md)). The control must be in the catalogue. |
| `since`, `until` | Evaluations evaluated in `[since, until)`, findings open at some point in it, and runs started in it. Without a window, the latest evaluation of each project, policy and rule, and the latest finished run of each kind. Timestamps need a time zone. |

The inventory section always lists every project in the group or project scope, whatever the other filters.

**Content.** Read in one `REPEATABLE READ`, read-only transaction, so every section describes the same moment. Each row carries its provenance.

| Section (CSV file) | Holds |
|---|---|
| `inventory` (`inventory.csv`) | Projects in scope as the inventory holds them at export time. |
| `evaluations` (`evaluations.csv`) | Stored results, with policy version, reason codes, expected and observed values, capability and collection status, `observation_id`, `evaluation_run_id` and, for an `excepted` result, `exception_id`. |
| `findings` (`findings.csv`) | Findings with their latest evaluation, the observation it judged and, while waived, `exception_id`. |
| `observations` (`observations.jsonl`) | Every observation those reference: source, `source_ref`, `collected_at`, `collection_run_id`, `collection_job_id`, payload, `payload_digest`, and `digest_valid` recomputed at export. A `false` is exported as it is, never hidden. |
| `policies` (`policies.csv`) | The exact policy versions referenced: name, version, `yaml_digest`, `effective_at` and the source YAML. |
| `exceptions` (`exceptions.csv`) | Policy exceptions in scope, and every exception an exported evaluation or finding references: project, policy name, rule, `state`, `effective_state`, justification, decision and end notes, and the request, decision, expiry and end times. `effective_state` is the state at export time (database clock), counting a requested or approved exception past `expires_at` as `expired`, as the API does. People appear only as `user:<id>`. Exceptions are narrowed by project, group, policy, rule and window (one requested before `until` that had not ended, been rejected or expired before `since`); `outcome` and `finding_state` do not narrow them. |
| `collection_errors` (`collection_errors.csv`) | Projects and groups in scope that are missing, inaccessible or carry a collection error. |
| `collection_runs` (`collection_runs.csv`) | Collection and evaluation runs, with status, error and counts. |

The JSON document also holds the scope, the export ID, `generated_at` (database clock) and the collection and evaluation freshness at export time, and ends with row counts and the [manifest](#manifest-and-verification). The ZIP holds the same metadata in `export.json`, a `README.txt` describing the scope, the files and their limitations, and ends with `manifest.json` and `SHA256SUMS`. `unknown` and `unsupported` results, failed runs and unreachable resources are exported, never dropped.

**No credentials.** Observation payloads are already an allowlist. Every other text value passes through the log redactor (registered secrets, GitLab tokens, bearer and basic credentials, JWTs, credentials in URLs and `token=`-style parameters). A payload that would need redacting is withheld (`payload_withheld: true`, payload null) instead of altered, so its digest still describes the stored row. Policy YAML that needed redacting is marked `source_yaml_redacted`, and its `yaml_digest` then no longer matches the exported text.

**CSV safety.** A cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage return gets a leading apostrophe, so spreadsheets do not run it as a formula. Lists and objects are written as canonical JSON.

**Limits.** At most 100,000 rows (inventory, evaluations, findings, exceptions and collection errors together). A larger scope is a 422 before anything is sent; narrow it. The response is streamed from paged reads, so memory stays bounded, with `Cache-Control: no-store`.

**Reproducible.** The same evidence and scope give the same rows in the same order. ZIP entries have a fixed timestamp. Only the export ID, `generated_at` and the freshness `checked_at` differ, and with them the files and hashes that hold them (`README.txt`, `export.json`, the manifest and `SHA256SUMS`, and the JSON export's `metadata_sha256`).

**Audit.** `evidence.exported` is recorded when the export is accepted: actor, format, scope, planned row counts and instance. `evidence.export_completed` is recorded once every byte has been produced: the response's size and SHA-256, `manifest_sha256`, row counts, and each ZIP file's (or JSON section's) rows and SHA-256. Neither holds exported data. An export interrupted part way has no completion event.

For a readable summary of one framework over a period, see the [auditor report](#auditor-report) (PDF).

### Manifest and verification

Every export carries a manifest (BAL-028): `manifest.json` in a ZIP, written after every file it lists, or the `manifest` member at the end of a JSON export.

| Field | Holds |
|---|---|
| `manifest_format`, `export_format`, `package` | `baluarte.evidence-manifest/v8`, `baluarte.evidence-export/v6` (or `baluarte.evidence-package/v4`; v2 added `change_sets.csv` and `change_set_items.csv`, v3 assessments, evidence items and their files, v4 `post_merge_reviews.csv` and, when any link was open in the period, `compensating_controls.csv`), and `zip` or `json`. Version 2 added the exceptions section, `exception_id` on evaluations and findings, and the manifest's `exceptions` summary. Manifest version 3 added `population` and version 4 `control_mapping`; the export format did not change. Export version 3 and manifest version 5 add monitoring scope: `monitoring_excluded`, `exclusion_id` and `excluded_via` in the inventory, and `monitoring_scope` in the manifest. Export version 4 and manifest version 6 add `observation_ids` and `evidence_digest` to evaluations, and `evidence_package` to packages. Export version 5 and manifest version 7 add `tags` to the inventory and, only with `include_people`, the `time_entries` section and the manifest's `time_people` ([TIME_TRACKING.md](TIME_TRACKING.md#exports)). Export version 6 and manifest version 8 add, only with `include_people`, the `timesheets` and `timesheet_lines` sections (`timesheet_lines.jsonl` in a ZIP) and their counts in `time_people`; `baluarte-verify-export` recomputes each line's digest and each timesheet's digest from its lines ([TIME_CAPTURE.md](TIME_CAPTURE.md#acceptance-m166)). |
| `monitoring_scope` | The exclusions from monitoring in force (`id`, `target_type`, `target_id`, `target_path`, `since`, `justification_sha256`) and `excluded_projects`, the inventory projects in the export's scope they cover. Excluded projects appear only in the inventory, flagged; every other section leaves them out ([MONITORING_SCOPE.md](MONITORING_SCOPE.md#evidence)). |
| `control_mapping` | The framework control mapping in force: `mapping_version`, every effective rule type and control pair with its source, and every active organization change with the SHA-256 of its justification ([CONTROL_MAPPING.md](CONTROL_MAPPING.md#evidence)). |
| `export_id`, `generated_at`, `baluarte_version`, `instance`, `scope` | What was exported, when (database clock), by which version, from which GitLab. |
| `requested_by` | The requester's internal user ID (`user:<id>`), as in the audit log. Names and email addresses are not copied into the package; the audit log and user table resolve the ID. |
| `files` (ZIP) | Every other file except `SHA256SUMS`: name, rows (CSV records without the header, or JSON lines), bytes and SHA-256 of its bytes. |
| `sections`, `metadata_sha256` (JSON) | Each section's rows and SHA-256 over the canonical JSON of each row followed by a newline, in document order; and the SHA-256 of the canonical JSON of the metadata members (`format`, `export_id`, `generated_at`, `instance`, `scope`, `freshness`). |
| `counts` | Rows per section. |
| `policies` | Each policy version referenced: ID, name, version, `yaml_digest`, and whether its exported YAML was redacted. |
| `evaluations` | Exported results by outcome, and how often each unknown reason occurs. |
| `observations` | Count, count by collection status, how many had `digest_valid: false` (with their IDs, up to 1,000), how many payloads were withheld, and how many observations have no payload (could not observe). |
| `collection_errors` | Projects and groups in scope by type and state, and how many carry an error message. |
| `exceptions` | How many exceptions were exported, by effective state at export time. |
| `runs_not_succeeded` | Exported collection and evaluation runs that failed, were partial or were still running, with their (redacted) error. |
| `freshness` | Collection status per kind with its last success, and evaluation status, at export time. |
| `digests` | How every hash in the package is computed. |
| `population` | Which groups and projects the export can cover: `basis` (`instance`, `token_visibility` or `unknown`), `token_username`, `is_admin`, `admin_access` and `statement`, from the collection freshness at export time. Projects the token cannot see are absent from every section. Added in manifest v3. |
| `governance` | `require_review`: whether a baseline change needed a second person's approval when the export was made. Each change's own record (`policy_change`) says whether review was required for it and who approved it. |
| `operations` | The operating profile Baluarte itself ran to when the export was made ([COMPLIANCE.md](COMPLIANCE.md)): `configured`, `frameworks`, the operating `settings` (retention periods, session limits, review, legal hold, backup interval), the `posture` (`summary` by status and each control's `status`) and `exceptions_in_force` (`id`, `control_id`, `expires_on`). It describes Baluarte's own operation, not the GitLab instance. |
| `limitations`, `verification` | What the export does not establish, and how to check it. The population statement is the last limitation. |

Hashes use SHA-256. Canonical JSON means keys sorted, no insignificant whitespace, non-ASCII characters unescaped, UTF-8: the same form as observation and audit digests. A ZIP's `SHA256SUMS` lists every file including `manifest.json` in `sha256sum` format, so `sha256sum -c SHA256SUMS` (or `shasum -a 256 -c SHA256SUMS`) checks an extracted package with standard tools.

**Anchoring the manifest.** A file cannot hold its own hash, and anyone who can edit a package can rewrite its manifest and `SHA256SUMS` to match. So `manifest_sha256`, the SHA-256 of the manifest's canonical JSON, is recorded in the `evidence.export_completed` audit event and nowhere in the package. Comparing the two is what ties a package to what Baluarte produced; it is only as trustworthy as the audit record it is compared with, so prefer the copy shipped outside the database by [audit log shipping](COMPLIANCE.md#audit-log-shipping) or in the `baluarte.audit` log stream (see [Audit limitations](#audit-limitations)).

**Verifying.** `baluarte-verify-export <file> --manifest-sha256 <value from the audit event>` checks a ZIP or JSON export offline, with no database: every file or section against the manifest, a ZIP against `SHA256SUMS`, no file missing or unlisted, the counts, and every observation's `payload_digest` recomputed from its payload. It exits 0 when every check passes, 1 when any fails and 2 when the file cannot be read. The verifier prints the manifest's population statement when it has one; a manifest from before population (v2) still verifies. Evidence that was already invalid when exported (`digest_valid: false`) and withheld payloads are reported as warnings: the export shows them truthfully, so they do not fail the package. Without `--manifest-sha256` it says the manifest itself was not checked. A `baluarte.evidence-export/v2` or `v3` package must contain its exceptions (`exceptions.csv`, or the `exceptions` section), and the manifest's exception count must match; a package from before exceptions (`v1`) is still accepted and checked against what its own manifest lists. For an evidence package v3 or a register export v2 it also checks the [evidence management records](EVIDENCE_MANAGEMENT.md#exports-and-acceptance-m156): each `evidence/files/<sha256>` against its name, each citation against what it cites and its digest (or a known reason it is absent), and that no assessment was reviewed by its assessor outside development mode. It also checks [issue register exports](ISSUE_REGISTER.md#exports) (`baluarte.register-export/v1` and `v2`): every `files/<sha256>` against its name, every cited attachment present or listed as missing, and the issue-to-control index against the issues and captures in the package. It checks [audit releases](RELEASE_GOVERNANCE.md#audit-release-export-rg4) (`baluarte.release-export/v1`) too: every `reports/<sha256>` against its name and `reports.csv`, and every observation the release and its changes cite present. The verifier is one standard-library file (`backend/src/baluarte/evidence/verify.py`) and also runs as `python3 verify.py <file>` on Python 3.9 or later.

What verification does not show: rows changed in the database before the export together with their digests, deleted or forged rows, or anything about GitLab's own records. The digests are not anchored outside the database.

## Evidence package for an audit period

`POST /api/v1/evidence/packages` (`evidence:package`: admin, analyst and auditor) builds one ZIP for a period: results as of its end, every change that landed in it, a reproducible sample of merge requests and direct pushes (drawn with a recorded seed), every version of each sampled change, the template change sets active in the period with their records ([CONFIGURATION_TEMPLATES.md](CONFIGURATION_TEMPLATES.md#records)), the control mapping and monitoring scope in force at the end, the approved control assessments for the period with their citations and the accepted evidence items with their files ([EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md#exports-and-acceptance-m156)), and a README on verifying it. Its manifest adds `evidence_package`; `baluarte-verify-export` also checks the change evidence digests and redraws the sample. Audited as `evidence.package_created` and `evidence.package_completed`; `GET /api/v1/evidence/packages/{export_id}` returns the seed and manifest hash. See [CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#evidence-package).

Set `report` to a framework (`"report": "soc2"`) to add the [auditor report](#auditor-report) for the same period and groups as `report.pdf`; this also needs `evidence:export`, as the report on its own does (403 otherwise). It is built from the package's own snapshot, with the package's export ID as its report ID, and is listed in `manifest.json` (with `rows` 0) and `SHA256SUMS` like every other file, so `baluarte-verify-export` and `sha256sum -c` cover it; the manifest's `scope` records `report`. The manifest's shape is unchanged, so its format stays the current `baluarte.evidence-manifest` version (v8).

## Auditor report

`POST /api/v1/evidence/reports` (`evidence:export`: admin and auditor) returns a PDF for one framework (`soc2`, `iso27001` or `nist_800_53_moderate`) and a period, for an auditor or a manager who hands evidence to one:

```json
{"framework": "soc2", "from": "2026-07-01T00:00:00Z", "to": "2026-10-01T00:00:00Z", "groups": ["acme/payments"]}
```

`groups` is optional, as for the package. The report is read exactly as the [evidence package](#evidence-package-for-an-audit-period) reads the period, in the same kind of `REPEATABLE READ`, read-only snapshot: results come from the latest evaluation run that finished by `to` (none is 409 `no_evaluation_run`), with the control mapping and monitoring scope in force then, and each control's status is the [control posture](CONTROL_MAPPING.md) computed from that run over the projects in scope. Validation and refusals are the package's: 422 for an invalid period or a group not in the inventory, 409 `not_configured`, `nothing_collected`, `period_not_over` or `no_evaluation_run`. The response has `Content-Disposition: attachment; filename="baluarte-<framework>-<from>-<to>.pdf"` (UTC, as `20260701T000000Z`), `Cache-Control: no-store` and the report ID in `X-Baluarte-Report-Id`.

| Section | Holds |
|---|---|
| Cover | Framework, period, scope, GitLab host (no path or credentials), the evaluation run used, report ID, generated at (database clock), Baluarte version, requester (`user:<id>`), the statement that the mapping is guidance and a met control is supporting evidence, not a certification, and the population statement. |
| Summary | Controls by status (met, not met, unknown, manual, not applicable, review overdue, no results, not covered); rule types evaluated out of every rule type Baluarte checks; projects in monitoring scope (and how many are archived, which are never evaluated), projects the run evaluated, and projects excluded; each collection kind's freshness at `to` (its status and last success by then). |
| Controls | Every control of the framework: ID, title, status, mapped rule types, and pass, fail, unknown (including unsupported) and excepted counts. |
| Our controls | Only when some of the organization's own controls map to the framework: each with its ID, name, owner, status from its own rules in the same run, the framework controls it maps to, and pass and fail counts; the versions in force at `to` ([own controls](OWN_CONTROLS.md#evidence-gaps-exports-and-the-auditor-report)). |
| Not met | For each not-met control, the failing project, baseline version, rule and rule type: at most 25 per control, then "And N more; see the evidence package". |
| Exceptions | Policy exceptions on rules mapped to the framework, and operating-profile exceptions on controls that support it, in force at some point in the period: scope, rule or control, state, justification, decision and expiry. |
| Organization mapping decisions | Not-applicable and manual changes in force at `to` for the framework, with justification, evidence reference and review-by date. |
| Attestations | Operating-profile attestations current at `to` for controls that support the framework: statement, attested and expiry dates. |
| Monitoring scope | Exclusions from monitoring in force at `to`, with justification. |
| Appendix | The baseline versions the run judged (name, version, `yaml_digest`), the control mapping version and how many organization changes were in force, and how to verify the report. |

People appear only as `user:<id>`. Every free-text value (justifications, statements, project and group paths) passes through the same redactor as exports, and is escaped before layout, so markup in it is printed as text, never applied. Empty sections say "None.". Detail tables other than the failing projects stop at 200 rows with the same pointer to the package; the package remains the complete record.

**Layout.** A4 with margins that also print on US Letter; a header with the framework and period and a footer with the report ID and "Page N of M" on every page; greys only, and status always written as text. Text is set in DejaVu Sans, embedded and shipped with Baluarte with its licence (`backend/src/baluarte/evidence/fonts/LICENSE_DEJAVU`). It covers Latin, Greek, Cyrillic and many other scripts; a character it lacks (Chinese, Japanese or Korean, for example) prints as an empty box rather than failing the report.

**Reproducible.** The PDF is rendered with reportlab in invariant mode, which fixes the creation date and document ID. The same evidence, scope and period give the same PDF apart from the report ID and generated-at, which appear on the cover and in every footer.

**Verifying.** The report is a summary. To check it, request the evidence package for the same period and groups (or request the package with `report` set, which holds this PDF as `report.pdf`), verify the package with `baluarte-verify-export`, and compare: `evaluations.csv` holds the run's results, `policies.csv` the baseline versions, `exceptions.csv` the policy exceptions, and the manifest's `control_mapping` and `monitoring_scope` the mapping and exclusions in force at `to`. Operating-profile attestations and exceptions are in the audit log (`compliance.attested`, `compliance.exception_requested`).

**Audit.** `evidence.report_created` is recorded when the report is accepted (actor, framework, period, scope, the evaluation run and instance) and `evidence.report_completed` once the PDF is built, with its size and SHA-256. Neither holds report content. A report included in a package is covered by the package's events instead: `evidence.package_completed` lists `report.pdf` with its SHA-256.

## Audit language

A rule evaluation is supporting evidence for an organization-defined control objective; it is **not** a SOC 2 certification, ISO 27001 certification, or NIST authorization. Mapping must be reviewed by the organization's compliance owner.

## Retention

The operating profile sets how long audit events, evidence and jobs are kept (365 days or more for audit events and evidence under SOC 2, ISO 27001 and NIST 800-53), and a daily job deletes what has expired; legal hold stops it. See [OPERATIONS.md](OPERATIONS.md#retention) for exactly what is deleted and what is always kept, and [COMPLIANCE.md](COMPLIANCE.md) for the profile.

Expiring audit events is itself evidence: each run is audited as `retention.expired` with the cutoffs, the counts per table and, for audit events, the first and last IDs deleted and a SHA-256 over their `details_digest` values in ID order. An export made before the deletion lets an auditor recompute that digest and confirm exactly which events were removed. Keep exports for at least as long as the period they cover. Not implemented: archiving before deletion, storage encryption (attested in the posture, not observed) and independent integrity anchors. Never export credentials or sensitive token values.

## Audit limitations

What the audit trail and evidence do and do not establish today:

- **Database administrators can rewrite history.** The `audit_event` triggers reject `UPDATE` and `DELETE`, but they are row-level: a PostgreSQL superuser or the table owner (the application's own database user, which in the Compose stack is also a superuser) can disable them, and `TRUNCATE` does not fire them at all.
- **Digests are not anchored.** `details_digest` (and `observation.payload_digest`) detects a row whose details changed without its digest; it does not detect a rewrite that recomputes the digest, a deleted row, or a forged one. Nothing chains rows or publishes digests outside the database yet.
- **The shipped copy is the independent record.** [Audit log shipping](COMPLIANCE.md#audit-log-shipping) copies every event, with its ID and `details_digest`, to a syslog or Elasticsearch/OpenSearch destination outside Baluarte, and retention keeps any event not yet delivered. Each committed event is also written to the `baluarte.audit` log, which a platform collector can ship instead. A copy the database administrators cannot alter is the main mitigation; without one the database is the only record. Comparing the destination's copy with the database (same IDs, same digests) shows rewritten or deleted rows up to the moment of shipping; a row changed before it shipped is shipped as changed.
- **Restores lose recent history.** Restoring a backup discards every event, observation and run recorded after the backup point; the shipped copy keeps the audit events. Record the restore itself (time, backup used, operator) outside Baluarte. Restore tests are recorded in `restore_run` with the backup used and what was checked, including every audit digest ([OPERATIONS.md](OPERATIONS.md#restore-tests)). Backups are encrypted to a key Baluarte does not hold, and each run's file name, size and SHA-256 are kept in `backup_run`.
- **Time comes from the database clock.** `occurred_at` and run times are PostgreSQL's `now()`; keep the database host on NTP.
- **Collection is at least once.** A job can run more than once after a crash or expired lease. Inventory upserts are idempotent, but run history can show an interrupted attempt next to the retry.
- **The inventory is what the token can see.** A token that is not a GitLab administrator sees only its user's groups and projects, so others are neither inventoried nor checked. The freshness report, the Dashboard, the Inventory page and every export state this population (`population`), but Baluarte cannot list what the token cannot see.
- **GitLab limits what can be shown.** Results depend on the token's visibility, the GitLab edition and tier, and GitLab's own retention of audit events and artifacts; `missing` means deleted or hidden, and capability probes record what was refused rather than inferring it.
- **The audit log checks itself on read.** `GET /api/v1/audit-events` (and the Audit log page) reports `digest_valid` for each event, recomputed from its stored details; like every digest here, it catches an edit that left the digest unchanged, not a rewrite.
- **Evidence is not certification.** See [Audit language](#audit-language): Baluarte records configuration evidence; it does not by itself establish compliance with any framework.

`deploy/compose/backup-restore-test.sh` demonstrates both the digest check and its limit: it rewrites a row with the trigger disabled and shows that the check catches it only because the digest was left unchanged.
