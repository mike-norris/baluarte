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
| M23.3 | GitHub sign-in: the OAuth web flow, the allowed organization, teams mapped to roles in the default workspace and per workspace, settings in the UI and the environment, tested against the scripted GitHub and then the test organization | Built |
| M23.4 | Acceptance: GitLab, GitHub and local sign-in on one deployment; docs, help, Helm and Compose brought up to date | Built: see [As built (M23.4)](#as-built-m234) |

## Local accounts (M23.1, M23.2)

- **Who they are.** A local account is an `app_user` like any other, with issuer `baluarte:local` and a random, permanent subject, so renaming an account never changes whose records are whose. Its username is unique without regard to case.
- **Passwords:**
  - Stored only as a salted scrypt hash (Python's standard library; no new dependency). The password itself is never stored, logged, audited or returned.
  - At least 12 characters, not one of a list of common passwords, and not the username. No rules on character classes (NIST SP 800-63B).
  - An administrator who creates an account or resets its password sets a temporary password; the person must choose their own at their next sign-in, before anything else.
- **Lockout.** Five wrong passwords in a row lock the account for 15 minutes; a successful sign-in resets the count. The answer to a wrong username, a wrong password, a locked account and a disabled account is the same, so it does not tell an attacker which. The sign-in endpoint shares the web server's per-address rate limit with the other sign-in endpoints.
- **Second factor.** When **Require MFA** is on, a local account must also give a code from an authenticator app, with the built-in authenticator and recovery codes that identity provider sign-ins use. **Require MFA** is one deployment-wide setting in the compliance profile (Settings → Compliance, `require_mfa`) and applies to every way of signing in. `BALUARTE_OIDC_REQUIRE_MFA=true` turns it on from the environment, and then it cannot be turned off in the UI. Migration `0074` moves a Require MFA saved with the identity provider settings into the profile. How a provider proves MFA (the preset, `amr`, `acr_values` and the authenticator-app fallback) stays with the identity provider settings.
- **Roles.** An administrator assigns a local account's roles in each workspace. They are read at sign-in and fixed for the session, as provider roles are; changing them ends the account's other sessions, so the new roles apply at once. A local account with no role anywhere cannot sign in. Administrator includes everything Analyst, Auditor and Manager allow, so those are dropped beside it when roles are saved; Finance is never included and is kept ([ADR-0020](architecture/ADR-0020-labor-cost.md)).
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

- **The flow.** GitHub's OAuth web flow on github.com (`/api/v1/auth/github/login`, then GitHub, then `/api/v1/auth/github/callback`), with `state` bound to the browser and PKCE. It uses an OAuth App owned by the organization, asking only for the `read:org` scope. The client secret is sealed like other credentials and never returned.
- **Who it is.** The person is identified by their GitHub user ID (issuer `https://github.com`), never by their login, which can change. Their login becomes the account's username, and their name (or login) the display name.
- **Who may sign in.** Only active members of the one allowed organization. Roles come from that organization's teams, by slug: the settings map teams to roles in the default workspace, and each other workspace maps its own (`workspace.github_team_roles`, migration `0075`; Workspaces → Edit → GitHub teams). GitHub teams are kept apart from identity provider groups, so a team and a group with the same name never grant each other's roles. Someone in no mapped team cannot sign in.
- **What is read.** `GET /user`, `GET /user/memberships/orgs/{org}` and `GET /user/teams`, once at sign-in. The access token is then revoked (`DELETE /applications/{client_id}/token`); Baluarte keeps no GitHub token.
- **Second factor.** GitHub does not report how a person signed in, so a GitHub sign-in counts as not proving a second factor. With **Require MFA** on, it continues to Baluarte's authenticator, as local accounts do.
- **Settings.** **Settings → GitHub sign-in** (`GET`/`PUT`/`DELETE /api/v1/settings/github-signin`, administrators of the default workspace) holds the organization, client ID, client secret and teams per role, and shows the callback URL to register. The secret is required the first time and whenever the client ID changes. Turning GitHub sign-in off is refused while it is the only way an administrator can sign in. Or set it in the environment, which then wins and is read-only in the UI:

  | Variable | Meaning |
  |---|---|
  | `BALUARTE_GITHUB_SIGNIN_ORGANIZATION` | The organization's login; only its members can sign in |
  | `BALUARTE_GITHUB_SIGNIN_CLIENT_ID` | The OAuth App's client ID |
  | `BALUARTE_GITHUB_SIGNIN_CLIENT_SECRET_FILE` | A file holding the OAuth App's client secret |
  | `BALUARTE_GITHUB_SIGNIN_ADMIN_TEAMS`, `_ANALYST_TEAMS`, `_AUDITOR_TEAMS`, `_MANAGER_TEAMS`, `_FINANCE_TEAMS` | Comma-separated team slugs granting each role in the default workspace; at least one |

- **Last administrator.** A GitHub team mapped to administrators counts as a way in for the guard on the last local administrator.
- **Audit.** A GitHub sign-in is `auth.login` with `"method": "github"` and the person's teams in the organization; a refusal is `auth.login_failed` with actor `github:<user id>` and a reason (`not_an_organization_member`, `no_mapped_team`, `scope_not_granted`, `token_error:<code>` and the like) that is not shown to the person. Saving and removing the settings are `settings.github_signin_updated` and `settings.github_signin_removed`.

### Setting it up

The same guide is in the app's help, under *Setting up GitHub sign-in*.

1. **Create the OAuth App.** As an owner of the organization, open `github.com/organizations/<org>/settings/applications` → **New OAuth App**:

   | Field | Value |
   |---|---|
   | Application name | `Baluarte`, or a name people will recognize when GitHub asks them to authorize it |
   | Homepage URL | Baluarte's address, such as `https://baluarte.example.com` |
   | Authorization callback URL | Baluarte's address followed by `/api/v1/auth/github/callback`; Settings → GitHub sign-in shows the exact value |
   | Enable Device Flow | Off |

   Register it, then **Generate a new client secret** and copy it (GitHub shows it once), with the client ID.
2. **Choose the teams.** Use existing teams or create them on the organization's **Teams** tab, such as `baluarte-admins` and `baluarte-analysts`, and add people to them directly. Baluarte uses each team's slug, the last part of `github.com/orgs/<org>/teams/<slug>`.
3. **Turn it on.** In Baluarte, **Settings → GitHub sign-in → Set up GitHub sign-in**: enter the organization, client ID, client secret and teams per role, and save. The sign-in page then offers **Sign in with GitHub**. Try it in a private window before signing out.

**If sign-in does not work:** a "redirect_uri is not associated" page on GitHub means the OAuth App's callback URL does not match the one in Settings exactly (scheme, host and port). "Not in a group or team that has access" means the person is not an active member or is in no mapped team; the audit log's reason says which. "Sign-in could not be completed" with a `token_` reason usually means the client secret was regenerated on GitHub.

## As built (M23.4)

- **Acceptance.** One deployment offered all three ways in on its sign-in page: single sign-on through a GitLab identity provider, GitHub sign-in for a test organization (an OAuth App owned by it, with an admin team and an analyst team), and a local account. Each signed in with the roles its mapping gave: GitLab and GitHub administrators through their group and team, and a local analyst whose first sign-in went through choosing a new password.
- **One person, several accounts.** Each way in is its own account (issuer and subject), so someone who signs in with GitLab and with GitHub is two users in Baluarte, each with the roles its own mapping gives. Baluarte does not link them; [People](TIME_CAPTURE.md) can link both to one person for time and approvals.
- **Last sign-in.** A local account whose first sign-in must choose a new password counts as signed in once it has chosen one, not when the temporary password was accepted.
- **Helm.** `auth.github` (organization, client ID, a Secret with the client secret, team slugs per role) sets GitHub sign-in from the chart, read-only in Settings, as `auth.oidc` does for the identity provider. `BALUARTE_PUBLIC_URL` and the session lifetimes are now passed whenever they are set, not only with `auth.oidc`, so a deployment that signs in only with GitHub or local accounts gets the right callback URL. `ci/github-signin-values.yaml` is linted and rendered in CI, and incomplete GitHub settings fail to render.
- **Compose.** The API service passes the `BALUARTE_GITHUB_SIGNIN_*` variables; Settings remains the usual way to set GitHub sign-in up.

## Not in M23

- Self-service password reset by e-mail, and accounts that sign up themselves.
- GitHub Enterprise Server sign-in.
- API tokens for non-browser clients ([ADR-0006](architecture/ADR-0006-server-side-oidc-sessions.md) still applies).
