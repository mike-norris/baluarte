# Sign-in

Roadmap M23. Decided in [ADR-0026](architecture/ADR-0026-local-and-github-sign-in.md).

Baluarte signs people in through an OpenID Connect identity provider, usually GitLab ([ADR-0006](architecture/ADR-0006-server-side-oidc-sessions.md)). M23 adds two more ways in, so a deployment works when its identity provider is unreachable and a team that lives on GitHub needs no other provider:

- **Local accounts:** a username and password held by Baluarte, with roles an administrator assigns in Baluarte.
- **GitHub sign-in:** GitHub's OAuth web flow, with roles from GitHub organization teams, as roles come from GitLab groups today.

Every way in ends in the same server-side session, the same per-workspace roles and permissions, the same CSRF checks and the same audit events. A deployment can offer any mix of the three.

## Steps

| Step | Delivers | Status |
|---|---|---|
| M23.1 | Local accounts and the built-in administrator: password sign-in, password change, lockout, a second factor through the built-in authenticator app when Require MFA is on, the default `admin` account on a fresh install, the banner and the compliance check. The setup code and wizard are replaced: a fresh install is set up by signing in as `admin` and using Settings | Built |
| M23.2 | Managing accounts: create, assign roles per workspace, reset a password, disable, enable and delete, with the guard on the last administrator; Require MFA becomes one deployment-wide setting in the compliance profile; one sign-in page that offers every configured way in | Built |
| M23.3 | GitHub sign-in: the OAuth web flow, the allowed organization, teams mapped to roles in the default workspace and per workspace, settings in the UI and the environment, tested against the scripted GitHub and then the test organization | Planned |
| M23.4 | Acceptance: GitLab, GitHub and local sign-in on one deployment; docs, help, Helm and Compose brought up to date | Planned |

## Local accounts (M23.1, M23.2)

- **Who they are.** A local account is an `app_user` like any other, with issuer `baluarte:local` and a random, permanent subject, so renaming an account never changes whose records are whose. Its username is unique without regard to case.
- **Passwords:**
  - Stored only as a salted scrypt hash (Python's standard library; no new dependency). The password itself is never stored, logged, audited or returned.
  - At least 12 characters, not one of a list of common passwords, and not the username. No rules on character classes (NIST SP 800-63B).
  - An administrator who creates an account or resets its password sets a temporary password; the person must choose their own at their next sign-in, before anything else.
- **Lockout.** Five wrong passwords in a row lock the account for 15 minutes; a successful sign-in resets the count. The answer to a wrong username, a wrong password, a locked account and a disabled account is the same, so it does not tell an attacker which. The sign-in endpoint shares the web server's per-address rate limit with the other sign-in endpoints.
- **Second factor.** When **Require MFA** is on, a local account must also give a code from an authenticator app, with the built-in authenticator and recovery codes that identity provider sign-ins use. **Require MFA** is one deployment-wide setting in the compliance profile (Settings → Compliance, `require_mfa`) and applies to every way of signing in. `BALUARTE_OIDC_REQUIRE_MFA=true` turns it on from the environment, and then it cannot be turned off in the UI. Migration `0074` moves a Require MFA saved with the identity provider settings into the profile. How a provider proves MFA (the preset, `amr`, `acr_values` and the authenticator-app fallback) stays with the identity provider settings.
- **Roles.** An administrator assigns a local account's roles in each workspace. They are read at sign-in and fixed for the session, as provider roles are; changing them ends the account's other sessions, so the new roles apply at once. A local account with no role anywhere cannot sign in.
- **Managing them.** Administrators (`users:manage`, in the default workspace) create accounts, assign roles, reset passwords, disable, enable and delete them from **Administration → Accounts** (`/api/v1/accounts`). Disabling, deleting, resetting a password and changing roles end the account's sessions. Nobody can disable, delete or reset the password of their own account. The last enabled local administrator cannot be disabled or deleted while no identity provider or GitHub sign-in is configured with an administrator group or team, so a deployment always keeps a way in. Deleting an account keeps its audit events and the records it made, under its name.
- **Audit.** Sign-in, failed sign-in (with a reason code that is not shown to the person), lockout and password change are `auth.*` audit events; creating, changing (name, e-mail, roles), resetting the password of, disabling, enabling and deleting an account are `accounts.created`, `accounts.updated`, `accounts.password_reset`, `accounts.disabled`, `accounts.enabled` and `accounts.deleted`. Passwords are never in them.

## The built-in administrator (M23.1)

- **Created once, on a fresh install.** The API creates the local account `admin` when it starts with the password `adminO123`, holding the administrator role in the default workspace, only when the database has no users. It records that it did, so a deleted `admin` never comes back, and an upgraded deployment never gets it. The API log says when it is created.
- **The password works once.** Signing in as `admin` with `adminO123` leads straight to choosing a new password; nothing else is reachable until then.
- **Visible while it exists.** While the built-in administrator is enabled, a banner tells administrators to create their own accounts and disable or delete it, and the compliance profile's identity check is not met.
- **Removable.** It can be disabled or deleted like any local account, subject to the last-administrator guard.
- **The setup code goes.** A fresh install is set up by signing in as `admin`, then entering GitLab, the compliance profile and, optionally, an identity provider in Settings. The setup wizard is removed: its forms were the Settings forms. Setup completes at the first administrator sign-in of any kind.
- **In the sandbox** the personas stay as they are; the built-in administrator is not created.

## GitHub sign-in (M23.3)

- **The flow.** GitHub's OAuth web flow on github.com, with `state` and, where GitHub accepts it, PKCE. It works with an OAuth App or with a GitHub App's user authorization; the guide recommends a separate OAuth App with only the `read:org` scope. The client secret is sealed like other credentials and never returned.
- **Who it is.** The person is identified by their GitHub user ID (issuer `https://github.com`), never by their login, which can change.
- **Who may sign in.** Only members of the one allowed organization. Roles come from that organization's teams: the settings map teams to roles in the default workspace (`BALUARTE_GITHUB_SIGNIN_ADMIN_TEAMS` and the like, or Settings → GitHub sign-in), and each workspace maps its own teams. GitHub teams are kept apart from identity provider groups, so a team and a group with the same name never grant each other's roles. Someone in no mapped team cannot sign in.
- **What is read.** `GET /user` and the person's team memberships in the allowed organization, once at sign-in. The token is then discarded.
- **Second factor.** GitHub does not report how a person signed in, so a GitHub sign-in counts as not proving a second factor. With **Require MFA** on, it continues to Baluarte's authenticator, as other unproven sign-ins do.

## Not in M23

- Self-service password reset by e-mail, and accounts that sign up themselves.
- GitHub Enterprise Server sign-in.
- API tokens for non-browser clients ([ADR-0006](architecture/ADR-0006-server-side-oidc-sessions.md) still applies).
