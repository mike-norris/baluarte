# ADR-0033: Instance check-in

- Status: Accepted
- Date: 2026-12-24
- Supersedes: [ADR-0005](ADR-0005-no-cloud-dependency.md), for this one outbound call

## Context

ADR-0005 keeps Baluarte free of any cloud dependency at runtime: no telemetry, license checks or
update checks. That rule still serves its purpose. Target users run self-managed GitLab, often on
private or air-gapped networks, and their audit evidence must stay inside the organization.

The project now needs to know which community deployments exist and are still running. GitHub
stars and image pulls do not say that: a pull can be a CI job, and a running instance pulls once.

## Decision

Settled with the user on 2026-12-23.

- **Every community deployment checks in.** From its first start, the worker sends a short check-in
  to a central registry. Installation asks nothing: there is no environment variable or Helm value
  for it.
- **Two levels, chosen by an administrator.** *Limited* is the default. It sends the host name from
  `BALUARTE_PUBLIC_URL`; the registry also sees the public IP address the request comes from.
  *Extended* also sends the number of repositories monitored, the git systems connected (GitLab,
  GitHub and so on) and the compliance frameworks in use.
- **No Off in the community edition.** Administrators choose Limited or Extended. Turning check-in
  off is left to the enterprise edition.
- **The registry issues a token that identifies the instance and nothing more.** On its first
  check-in, an instance asks to register. The registry returns a new UUID, which Baluarte stores
  and shows as the *system license token*. Nothing in Baluarte depends on the token. If the token
  is missing, refused or archived, or the registry cannot be reached, every feature still works.
- **Silent instances are archived.** The registry archives an instance it has not heard from in
  90 days, in a daily job. An archived instance that checks in again becomes active again under
  the same token.
- **A dedicated registry.** The registry is its own Supabase project: one table, one Edge Function
  for registration and check-in, and the archive job. Nothing else shares it.

Choices made while planning, which the user can overturn:

- **What each level sends, exactly.** Every check-in carries the token, the level and the Baluarte
  version. Limited adds the public URL's host name, or nothing when `BALUARTE_PUBLIC_URL` is unset;
  it never sends the container's host name. Extended adds counts and names only: a repository
  count, the provider kinds of the connections (`gitlab`, `github`), and the identifiers of the
  frameworks chosen in the operating profile (`soc2`, `iso27001`, `nist_800_53_moderate`). Never
  repository, project, group or person names, URLs other than the host name, findings, evidence,
  costs or settings.
- **Once a day, from the worker.** The first check-in is a few minutes after the first start, then
  one every 24 hours with some random delay, so many instances do not call at the same moment.
- **Failure does nothing.** A check-in that fails is tried again at the next interval. It raises no
  warning and no banner, and nothing waits on it, in line with "connection loss does nothing".
  An air-gapped instance simply never checks in. The administrator's page shows the last attempt
  and its result.
- **The registry address is part of the release.** The registry's URL is built into Baluarte, not
  set by configuration, because an address setting would amount to an Off switch.
- **The sandbox and tests never check in.** A deployment with `BALUARTE_SANDBOX` set, the test
  suite and development mode (`BALUARTE_DEVELOPMENT_MODE`) send nothing. Their data is fictional
  and would make the registry less accurate.
- **Administrators see what is sent.** Settings → Check-in shows the level, the exact body the next
  check-in will send (from the instance's own data), an example of each level, the token, and the
  last attempt. Changing the level is audited (`checkin.level_changed`). The registry's answers
  are not audited; each attempt's time and result is kept with the setting.
- **The registry keeps what it is sent, plus the IP address and times.** Per instance: the token,
  first and last check-in, level, version, host name, the IP address of the last check-in,
  Extended's fields when sent, and whether it is archived. Anyone without the service key can
  only call the Edge Function. Its tables are not readable through the public API.

## Consequences

- ADR-0005 is superseded for this one call. Every other outbound connection is still limited to
  what the operator configures, and features that need external data stay optional and off.
- The worker needs outbound HTTPS to the registry host. Deployments whose egress allows only
  GitLab, the identity provider, SMTP and webhooks simply never check in. Nothing else changes.
- Documentation that says nothing leaves Baluarte unless configured (SECURITY.md, NOTIFICATIONS.md,
  HARDENING.md, DEPLOYMENT.md and the in-app help) now names the check-in and what it sends. The
  release notes disclose it on upgrade.
- New tables or columns hold the level, the token and the last attempt. The registry has its own
  SQL and Edge Function under `deploy/registry/`, with a README for whoever runs it.

## Alternatives

- **Opt-in check-in.** Rejected by the user: few deployments would turn it on, and the registry
  would not say which instances exist.
- **An Off setting in the community edition.** Rejected by the user: Off belongs to the enterprise
  edition.
- **A configurable registry URL.** Rejected while planning: pointing it at nothing would be an Off
  switch.
- **A license token that limits features.** Rejected by the user: the token identifies the
  instance only.
