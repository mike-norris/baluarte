# Security architecture and threat model

## Assets and trust boundaries

Protect GitLab API tokens, OIDC sessions, organization policies, inventory, audit evidence, exports, and database backups. Boundaries: browser/API, API/database, worker/GitLab, deployment/secret store, export recipient.

## Minimum controls

- OIDC authorization-code flow with PKCE where applicable; validate issuer, audience, signatures, expiration; CSRF-safe session handling.
- Server-side RBAC: admin, analyst, auditor, manager. Deny by default.
- Collection uses read-only provider credentials; minimize scopes and document required permissions per provider. Every write path has its own credential, deployment switch and allowlist ([ADR-0007](architecture/ADR-0007-remediation-constraints.md)).
- TLS to GitLab and web clients; no disabled certificate verification.
- Secrets through mounted files or external secret systems; never in repository, logs, or exports.
- API rate limiting, input validation, request timeouts, pagination bounds, retry/backoff.
- Safe export authorization, content-disposition, output escaping, no secret-bearing raw responses.
- Audit logs for login, policy changes, export generation, and administrative actions.
- Signed/versioned container release process and dependency scanning.

## Authentication and authorization

Implemented as described in [ADR-0006](architecture/ADR-0006-server-side-oidc-sessions.md): the API completes the OIDC authorization code flow with PKCE and gives the browser only an opaque `HttpOnly` session cookie. Sessions are stored as SHA-256 digests with idle (default 60 minutes) and absolute (default 8 hours) expiry. State-changing requests require the `X-CSRF-Token` header returned by `GET /api/v1/auth/me`. Every route requires a session except health, readiness, `/auth/login` and `/auth/callback`.

Roles come from the identity provider's groups claim (`BALUARTE_OIDC_ADMIN_GROUPS`, `BALUARTE_OIDC_ANALYST_GROUPS`, `BALUARTE_OIDC_AUDITOR_GROUPS`, `BALUARTE_OIDC_MANAGER_GROUPS`, `BALUARTE_OIDC_FINANCE_GROUPS`, or the same lists in the stored OIDC settings); a user in no mapped group cannot sign in, and a user in several gets every matching role. These groups grant roles in the default workspace; every other workspace maps its own groups, and a user's roles are held per workspace ([WORKSPACES.md](WORKSPACES.md#several-workspaces)). Every request acts in one workspace, and its queries and exports see only that workspace's records. Settings shared by the deployment (`settings:manage` on the Settings page, notifications, audit shipping and compliance) need the permission in the default workspace. Endpoints check permissions:

| Permission | admin | analyst | auditor | manager | finance |
|---|---|---|---|---|---|
| `inventory:read`, `findings:read`, `evidence:read` | yes | yes | yes | yes | yes |
| `findings:manage` (change any finding's owner or deadline with a reason; managers only for the projects of their groups; a finding's owner may change their own without it; [EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md#finding-owners-and-deadlines-m155)) | yes | no | no | yes | no |
| `policy:write` (change baselines and where they apply; approve or reject others' proposed changes, never one's own) | yes | yes | no | no | no |
| `exception:request` | yes | yes | no | no | no |
| `exception:approve` (approve, reject, revoke; never one's own request) | yes | no | no | no | no |
| `remediation:plan` (create and submit dry-run remediation plans) | yes | yes | no | no | no |
| `remediation:approve` (approve or reject a plan; never one's own) | yes | no | no | no | no |
| `changes:plan` (build template change sets and save selections; withdraw one's own set) | yes | yes | no | no | no |
| `changes:approve` (approve or reject a change set, never one's own; apply, continue, cancel and roll back approved sets) | yes | no | no | no | no |
| `changes:review` (record a review of a change after it merged without one, never as its author or merger; [CHANGE_EVIDENCE.md](CHANGE_EVIDENCE.md#review-after-merge)) | yes | yes | no | yes | no |
| `evidence:export` | yes | no | yes | no | no |
| `evidence:manage` (add evidence items, edit and submit one's own drafts, check references; [EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md#evidence-items-m152)) | yes | yes | yes | no | no |
| `evidence:review` (accept or reject submitted evidence items, never one's own; read restricted items) | yes | no | yes | no | no |
| `assessments:write` (assess a control: write and submit one's own assessments; [EVIDENCE_MANAGEMENT.md](EVIDENCE_MANAGEMENT.md#control-assessments-m153)) | yes | yes | yes | no | no |
| `assessments:review` (approve or reject submitted assessments, never one's own) | yes | no | yes | no | no |
| `audit_log:read` | yes | no | yes | no | no |
| `settings:manage` (includes running GitLab diagnostics, and keeping people, departments and cost centers) | yes | no | no | no | no |
| `jobs:read` | yes | no | no | no | no |
| `compliance:read` (the operating profile, posture, compliance exceptions and attestations; changing them needs `settings:manage`) | yes | no | yes | no | no |
| `manager:read` (the manager overview, trends and manager scopes) | yes | yes | yes | yes | no |
| `time:read` (time summaries, never naming a person) | yes | yes | yes | yes | yes |
| `time:read_people` (time per person, within the manager's scope; administrators everywhere) | yes | no | no | yes | no |
| `tags:write` (create, edit, assign and unassign tags) | yes | yes | no | yes | no |
| `register:write` (selection rules, including or excluding an issue with a reason, proposing issue-to-control mappings and managing audit periods, in the [issue register](ISSUE_REGISTER.md)) | yes | yes | yes | no | no |
| `rates:read` (rates per person, the reporting currency and exchange rates; [LABOR_COST.md](LABOR_COST.md#finance-role-and-rates-m171)) | no | no | no | no | yes |
| `rates:manage` (set the reporting currency and the fiscal year start, add and end rates and exchange rates) | no | no | no | no | yes |
| `classifications:propose` (propose CapEx/OpEx classifications, withdraw one's own, read classifications, the review queue, policies and phases; [LABOR_COST.md](LABOR_COST.md#classification-m172)) | yes | no | no | yes | yes |
| `classifications:approve` (approve or reject proposals citing a policy version, never one's own) | no | no | no | no | yes |
| `capitalization:manage` (capitalization policies and their versions, project phases) | no | no | no | no | yes |
| `costs:read` (labor cost per line, person and total, which reveals rates; reads audited as `costs.viewed`; [LABOR_COST.md](LABOR_COST.md#cost-calculation-m173)) | no | no | no | no | yes |
| `periods:close` (close and reopen months of labor cost; [LABOR_COST.md](LABOR_COST.md#period-closing-m174)) | no | no | no | no | yes |
| `costs:export` (download a month's cost lines and reconciliation, which hold pay; audited as `costs.exported`; [LABOR_COST.md](LABOR_COST.md#reconciliation-and-exports-m175)) | no | no | no | no | yes |
| `portfolio:read` (portfolios, programs, initiatives and milestones; [PORTFOLIO.md](PORTFOLIO.md#planning-structure-m181)) | yes | yes | no | yes | yes |
| `portfolio:manage` (create and change plan items, product labels, links to work, dependencies, risks, assumptions, status reports, teams and allocations; see capacity) | yes | no | no | yes | no |
| `portfolio:costs` (approved time, cost, CapEx and OpEx, estimates and budget versus actual per initiative as aggregates; money from fewer than three people withheld; views audited as `portfolio.costs_viewed`; [PORTFOLIO.md](PORTFOLIO.md#time-budgets-and-cost-m185); also the cost report as aggregates, [REPORTING.md](REPORTING.md#as-built-m192)) | yes | no | no | yes | yes |
| `budgets:manage` (set initiative, department and cost center budgets) | no | no | no | no | yes |

Pay is held apart from administration ([ADR-0020](architecture/ADR-0020-labor-cost.md)): `rates:*`, `classifications:approve`, `capitalization:manage`, `costs:read`, `periods:close`, `costs:export` and `budgets:manage` belong to the `finance` role alone, so an administrator sees rates or makes accounting decisions only when also in a finance group. Rates are read and changed only in the default workspace, and their audit entries never carry the amounts.

Time per person is personal data ([ADR-0010](architecture/ADR-0010-time-tracking-personal-data.md)). Besides `time:read_people`, a manager sees it only for the groups an administrator assigned them ([MANAGER_SPACE.md](MANAGER_SPACE.md#manager-scopes)); `BALUARTE_TIME_PER_PERSON=false` turns it off for everyone; every read is audited as `time.people_viewed` with the filters only; and the text written with a time log is never stored ([TIME_TRACKING.md](TIME_TRACKING.md)).

Exceptions separate duties: the user who requests one cannot approve or reject it, which the API and a database constraint both enforce. With the default role mapping only admins approve, so a deployment that wants two people involved needs at least two admins, or an analyst requesting and an admin approving.

Baseline changes can separate duties too: with "Require a second person to approve baseline changes" on (Settings, off by default), a new version, assignment or unassignment waits until another user with `policy:write` approves it, enforced by the API and the database. While it is off, each change is still recorded, marked self-approved ([POLICY_ENGINE.md](POLICY_ENGINE.md#reviewing-baseline-changes)).

### Multi-factor authentication

The identity provider proves the second factor, and Baluarte checks the proof. The ID token's `amr` claim (RFC 8176) must hold one of the accepted values. Only the ID token counts, never userinfo. With **Require MFA** on, a sign-in without that proof is refused (`mfa_required`, audited as `mfa_not_proven`). With it off, the sign-in goes ahead and its session records that no second factor was proven. Each session records how MFA was proven (`user_session.mfa_method`), and each `auth.login` audit event records whether it was proven and the `amr` values the provider sent.

A preset knows how a provider asks for MFA (`acr_values`) and reports it (`amr`):

| Preset | `acr_values` sent | Accepted `amr` |
|---|---|---|
| `generic` | none | `mfa` |
| `okta` | `urn:okta:loa:2fa:any` | `mfa` |
| `auth0` | `http://schemas.openid.net/pape/policies/2007/06/multi-factor` | `mfa` |

Set the preset in Settings > Identity provider, or with `BALUARTE_OIDC_PRESET`, `BALUARTE_OIDC_MFA_AMR` and `BALUARTE_OIDC_ACR_VALUES` (Helm: `auth.oidc.mfa`). **Require MFA** is one deployment-wide setting in Settings > Compliance (`require_mfa` in the profile), applying to identity provider and local account sign-ins alike; `BALUARTE_OIDC_REQUIRE_MFA=true` turns it on from the environment. The `amr` and `acr_values` settings override the preset's. Asking is not proof: the provider must still enforce MFA. In Okta, use an authentication policy that requires two factors. In Auth0, use an Action that requires MFA when the multi-factor `acr_values` is asked for. Then turn on Require MFA and test a sign-in in another window before you sign out, since a provider that does not report `amr` locks everyone out. The `identity-mfa` control is met while MFA is required and every live session began with it. A provider that enforces MFA but does not report it can be attested instead.

### Built-in TOTP

When the provider cannot report MFA in `amr`, Baluarte can ask for the second factor itself. Turn on **Require MFA** in Settings > Compliance and **Ask for a code from an authenticator app** in Settings > Identity provider (`BALUARTE_OIDC_MFA_TOTP=true`, Helm `auth.oidc.mfa.totp`). It needs `BALUARTE_SECRET_KEY_FILE`. A sign-in the provider proved still goes straight in. Any other sign-in continues to `/mfa`:

- **Waiting for a code.** The session grants nothing until a code is entered. Every other endpoint answers 401, and the session ends after 10 minutes. Entering a code changes the session cookie, and the session's lifetime starts then.
- **First sign-in.** The person scans a QR code into an authenticator app (Authy, Google Authenticator, 1Password, Microsoft Authenticator) and enters a code from it. This confirms the app and shows 10 recovery codes once. Whoever passes the provider first sets up the app, so ask people to sign in soon after you turn this on.
- **Codes.** Codes follow RFC 6238: HMAC-SHA1, 6 digits and 30-second steps. A code is accepted one step either side of now, and never twice. Each recovery code works once.
- **Wrong codes.** After 5 wrong codes, the sign-in ends.
- **Storage.** The app's secret is sealed with the secret key, bound to the user (`user_totp`). `baluarte-reencrypt-secrets` re-seals these secrets when the key rotates. Recovery codes are stored as SHA-256 digests only.
- **Lost phone.** If a person loses their phone and recovery codes, an administrator resets their authenticator in Settings > Authenticator apps. The reset removes the app and recovery codes and ends the person's sessions, and their next sign-in sets up a new app. Administrators cannot reset their own.
- **Audit.** The audit log records `auth.mfa_challenged`, `auth.mfa_failed`, `auth.mfa_enrolled` and `settings.mfa_reset`. `auth.login` is recorded once the code is accepted, with `mfa_method` `totp` or `recovery`.

Sign-in, failed sign-in (with a reason code) and sign-out are written to `audit_event`. Callbacks that do not match a sign-in started by the same browser are logged but not audited, so anonymous requests cannot grow the append-only audit table. The bundled web server rate limits the sign-in and setup endpoints per client address (5 requests a second, bursts of 20; 429 beyond that). Behind a proxy all clients share the proxy's address, so add a per-client limit at the ingress if sign-in floods are a concern. Production settings: [HARDENING.md](HARDENING.md).

## Secrets and logs

- Secrets set by the deployment are read only from files named by `<NAME>_FILE` (Docker or Kubernetes secret mounts). Setting a secret directly in the environment, or a password inside `BALUARTE_DATABASE_URL`, is a configuration error. Secret values are never returned by the API: `GET /api/v1/settings` reports them only as `configured` or `not_set`.
- The GitLab token and OIDC client secret can instead be entered in the web UI. See the next section. The audit shipping destination's Elasticsearch API key or password can only be entered there, and is sealed the same way. So can the notification SMTP password and chat webhook URL ([NOTIFICATIONS.md](NOTIFICATIONS.md)); the webhook URL is treated as a secret because it embeds its token.
- All processes log one JSON object per line to stdout (`BALUARTE_LOG_FORMAT=text` for development). Uvicorn's loggers are routed through the same handler.
- Every log line is redacted after formatting: values of secrets read from files, credentials in URLs, `Bearer`/`Basic` credentials, GitLab tokens (`glpat-` and other `gl*-` prefixes), JWTs, and the values of sensitive parameters (`private_token`, `access_token`, `token`, `password`, `secret`, `client_secret`, `code`, `state`, ...). This covers the authorization code and state in the OIDC callback's access-log line. Redaction is pattern-based defence in depth; code must still avoid logging secrets.
- Background job errors store only messages written for storage; unexpected exceptions are recorded by type name.

## Setup and secrets entered in the web UI

[ADR-0008](architecture/ADR-0008-settings-in-the-database.md) has the reasoning.

- **Built-in administrator.** A fresh installation creates one local account, `admin`, with a published password that only lets it choose a new one ([SIGN_IN.md](SIGN_IN.md)). It is created once, only while the database has no users, and never in the sandbox. Until its password is changed anyone who can reach Baluarte can take it, so sign in straight after installing. While it can sign in, administrators see a banner and the compliance control `builtin-admin` is not met.
- **Local accounts.** Passwords are hashed with scrypt (N=2^15, r=8, p=1, random salt) and checked in constant time; at least 12 characters, not a common password, not containing the username. 5 wrong passwords in a row lock the account for 15 minutes. Every refusal is the same 401, and an unknown username costs the same hash, so the answer does not tell which usernames exist. Failures on an existing account are audited; for an unknown username they are only logged. Sign-in needs the `X-Baluarte-Sign-In` header, which a cross-site form cannot send, and a matching `Origin` when the browser sends one. With Require MFA on, local accounts also give a code from the built-in authenticator.
- **Completion.** Setup completes at the first sign-in by an administrator, of either kind. Settings changes need `settings:manage` (`/api/v1/settings/oidc`, `/api/v1/settings/gitlab`, CSRF-protected).
- **Precedence.** When the environment configures sign-in or GitLab, that section comes only from the environment and the UI cannot change it (409). 
- **Sealing.**
  - Stored secrets are sealed with AES-256-GCM under the key in `BALUARTE_SECRET_KEY_FILE` (32 random bytes, base64: `openssl rand -base64 32`), with a random nonce and the secret's name as associated data. They are never returned, and audit events record only that a secret was replaced or cleared.
  - Without the key, secrets cannot be saved. With a different key, they cannot be read, and sign-in or collection reports a configuration error.
  - Back up the key separately from the database: a database backup alone does not expose the secrets, and the key alone is useless.
- **Rotating the key.** Write a new key to `BALUARTE_SECRET_KEY_FILE`, the old one to `BALUARTE_SECRET_KEY_PREVIOUS_FILE` (read only to decrypt), restart, run `baluarte-reencrypt-secrets` (which also re-seals built-in TOTP secrets), then remove the previous key. If the key is lost, enter the GitLab token and client secret again on the Settings page; nothing else is affected.
- **Where stored secrets go.** A stored secret is only ever sent to the host it was entered for. Changing the issuer or GitLab URL requires entering it again, and "test with the stored token" works only for the stored URL.
- **Outbound requests.** The discovery and connection tests make the API send `GET` requests to the URL entered, https only, never following redirects.
- **Risk while setup is open.** Anyone who can read the API log or run a command in its container can complete setup. Complete it promptly after installing, and keep API logs private.

## Notifications and outbound traffic

Baluarte needs no internet access. The worker's one call to a fixed address is the daily [instance check-in](#instance-check-in), and nothing waits on it. [Notifications](NOTIFICATIONS.md) are off until an administrator turns on a channel, and only then does the worker connect out, and only to the SMTP server and webhook host entered.

- **Always TLS, always verified.** SMTP uses STARTTLS (refusing a server that does not offer it, before any credential is sent) or implicit TLS; the webhook must be https and redirects are not followed. Certificates are verified against the system trust store or a CA entered with the channel, as for audit shipping; there is no option to turn verification off.
- **Secrets.** The SMTP password and the webhook URL are sealed in `app_secret`, never returned (`configured` or `not_set`), registered with the log redactor when read, and kept out of audit details, delivery errors and test results. A stored SMTP password is sent only to the host and username it was entered for.
- **No personal data in messages.** Messages carry counts, project paths, rule IDs and links to Baluarte, never people's names or email addresses. A personal project's path names its owner, so it is shown as "personal project" with its GitLab ID. Audit events record the number of recipients, not their addresses.
- **Audit.** Every settings change (`notifications.settings_changed`) and test (`notifications.test_sent`) is audited; every delivery is recorded in `notification_delivery`.

## Instance check-in

Once a day the worker sends a short check-in to the project's instance registry ([ADR-0033](architecture/ADR-0033-instance-check-in.md)), so the project knows which deployments are running.

- **What is sent.** At the Limited level (the default): the token the registry issued, the level, the Baluarte version and the host name of `BALUARTE_PUBLIC_URL` (nothing when it is unset). Extended adds the number of active repositories, the provider kinds of the connections (`gitlab`, `github`) and the identifiers of the frameworks chosen in the operating profile. Never names of repositories, projects, groups or people, other URLs, findings, evidence, costs, settings or secrets. The registry also sees the public IP address the request comes from. Settings → Check-in shows the exact body the next check-in sends.
- **The token identifies only.** It is a random UUID the registry issues on the first check-in. Nothing in Baluarte depends on it: a missing, refused or archived token, or an unreachable registry, changes nothing.
- **How it is sent.** One HTTPS `POST` to an address built into the release, `https://aeaokkdqiexayzlivfbd.supabase.co/functions/v1/baluarte-registry` (Settings → Check-in shows it too), with TLS verification always on, redirects never followed and a 15-second timeout. A failure is recorded on the row (an HTTP status or an error kind, never a body) and tried again the next day; it raises no alert.
- **Who decides.** Administrators choose Limited or Extended; each change is audited (`checkin.level_changed`). The API is `GET /api/v1/settings/check-in` and `PUT /api/v1/settings/check-in` `{"level": "limited" | "extended"}` (`settings:manage`, the PUT CSRF-protected; any other level is 422). The community edition has no Off. The sandbox and development mode (`BALUARTE_DEVELOPMENT_MODE=true`) never check in. A deployment whose egress does not reach the registry simply never checks in.
- **The registry.** A Supabase project of its own (`deploy/registry/`). Its table is private: row-level security on with no policies, and nothing granted to the public roles. Instances silent for 90 days are archived.

## GitLab credential

- One token for one instance (ADR-0004), read from `BALUARTE_GITLAB_TOKEN_FILE` or entered in the web UI (sealed, see above). Baluarte only issues `GET` requests (GraphQL queries for security policies included, see [GITLAB_INTEGRATION.md](GITLAB_INTEGRATION.md#graphql-over-get)) and needs only the `read_api` scope. Use a dedicated non-admin bot or auditor user. To cover the whole instance without an auditor user, an administrator can issue a token with `read_api` and `admin_mode`: `admin_mode` grants no write access by itself, it only lets the token use administrator access when Admin Mode is on. Diagnostics flag an administrator's token only when it can write or its scopes cannot be read; a `read_api` (+ `admin_mode`) token passes. The population statement says the inventory covers the whole instance only once an admin-only read succeeds.
- The token travels only in the `PRIVATE-TOKEN` header to `BALUARTE_GITLAB_URL`, which must be `https`. Redirects are never followed, and pagination refuses `Link` next-page URLs outside the configured API, so neither can forward the token to another host. TLS verification is always on; a private CA is added with `SSL_CERT_FILE`.
- Error messages stored or returned for GitLab failures contain the status and endpoint path only, never response bodies, query strings or the token.
- Access-control evidence keeps as little personal data as the rules need: the usernames, access levels, account states and membership expiry of members with Maintainer or Owner access and of members whose account is not active, and counts for everyone else. Names, emails and IDs are not stored. Project access tokens are stored by name, scopes, role and dates; token values are never requested or stored ([GITLAB_INTEGRATION.md](GITLAB_INTEGRATION.md#access-controls)). These observations follow the same retention as other evidence.
- The token is mounted into the API (diagnostics) and the worker (capability detection and collection) only. Capability detection calls `GET /license`, which is administrator-only; a least-privilege token gets 403 there by design and the tier is reported as unknown.
- Diagnostics (`POST /api/v1/gitlab/diagnostics`, admin, CSRF-protected) warn when the token has write scopes (`api`, `write_repository`, ...), belongs to an administrator, or expires within 30 days, and fail when it is revoked, expired, lacks `read_api`, or its user is blocked. Checks that cannot run are `unknown`, never `ok`. Each run is audited (`gitlab.diagnostics_run`).

## Remediation plans

Plans (BAL-031, [REMEDIATION.md](REMEDIATION.md)) describe GitLab changes that would fix open findings; **creating, submitting or approving one changes nothing in GitLab**. Tests run every planning path with network requests forbidden, and check that the GitLab client can only send `GET`.

Applying an approved plan (BAL-032, [ADR-0012](architecture/ADR-0012-remediation-writes.md)) is the only remediation write.
- **Off by default:** it needs `BALUARTE_REMEDIATION_WRITES=true` and a remediation write token. That token is separate from the read token and the label write token, sealed, never returned or logged, and decrypted only by the worker's applier.
- **Two requests only:** the writer can restrict a project's visibility (never widen it) and create a Maintainer-only protection for a default branch. It cannot delete, unprotect or change an existing protection.
- **Checked, sent once, verified:** each step is checked with a fresh read first, sent once and never retried, and verified by reading back with the read-only token. Every request and outcome is audited.

The read token never gains write scopes. On GitLab Free, GitLab keeps no audit record of these changes, so Baluarte's audit trail is the only one.

Plans separate duties like exceptions: the creator cannot approve or reject their own plan (API and database constraint). Approval names the plan digest the approver reviewed and is refused when the plan is stale.

## Control mapping

Changing which controls a rule supports changes what an auditor sees, so it is held to the same standard as a baseline change: it needs `policy:write`, carries a justification, follows the second-person review setting (the proposer cannot decide their own change), and is append-only in the database with every step audited. Exports record the mapping in force with a digest of each justification ([CONTROL_MAPPING.md](CONTROL_MAPPING.md)).

## Audit trail

`audit_event` rows are append-only (database triggers) and carry a SHA-256 digest of their canonical details. Details are redacted before hashing. Each committed event is also written to the `baluarte.audit` logger as a JSON line with an `audit` field (id, actor, action, resource, details, digest), so a log collector can keep an independent copy; rolled-back actions are not logged. [Audit log shipping](COMPLIANCE.md#audit-log-shipping) sends every event from the database to syslog over TLS or Elasticsearch/OpenSearch over https, always verifying the server's certificate (against the system trust store or a CA entered with the destination), and retention keeps any event not yet delivered. Admins and auditors read the trail through `GET /api/v1/audit-events`, which recomputes each digest (`digest_valid`), and on the web UI's Audit log page.

The application's database role may only read and add audit events ([DEPLOYMENT.md](DEPLOYMENT.md#database-roles)). Old events are removed only by the retention job through `baluarte_expire_audit`, a `SECURITY DEFINER` function owned by the schema owner that never deletes events younger than 30 days and records a digest of what it deleted; `baluarte-migrate` must grant the application role `EXECUTE` on it. The posture checks both: `audit-protection` is met only when the role is not a superuser, does not own `audit_event` and holds no `UPDATE`, `DELETE` or `TRUNCATE` on it, and `audit-integrity` recomputes every digest ([COMPLIANCE.md](COMPLIANCE.md)).

## Backups

Database backups contain inventory, evidence and the audit trail, stored secrets only sealed (useless without the secret key, which is backed up separately), and session cookies only as digests. The `baluarte-backup` service connects as `baluarte_backup`, a role that can read every table and add only to `backup_run`, and encrypts each dump to an age public key before it reaches the disk; keep the private key offline, since anyone holding it and a backup can read the audit trail. Store a copy off the database host, restrict restore access like database access, and revoke all sessions after restoring to an earlier point. The posture checks that encrypted backups arrive on time (`backups`); copying them off the host and testing a restore are attested (`backup-offsite`, `restore-test`). Procedures, verification and retention are in [OPERATIONS.md](OPERATIONS.md); what the audit trail can and cannot prove is in [AUDIT_EVIDENCE.md](AUDIT_EVIDENCE.md#audit-limitations).

## Threats to test

Credential theft, privilege escalation, forged webhook payloads, stale inventory reported as green, manipulated evidence, unauthorized export, GitLab API outages, cross-project data leaks, job duplication, malicious YAML, and compromised dependencies.

## Security posture caveat

A SHA-256 hash detects changes only if the reference digest is protected. Stronger assurances require append-only storage, signed manifests, or independently anchored digests. Define evidence retention and backup controls before production use.
