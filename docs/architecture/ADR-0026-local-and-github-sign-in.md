# ADR-0026: Local accounts and GitHub sign-in

- Status: Accepted
- Date: 2026-12-06

## Context

[ADR-0006](ADR-0006-server-side-oidc-sessions.md) signs everyone in through one OpenID Connect identity provider and takes roles from its groups. In practice that provider is usually GitLab. When GitLab cannot be reached (a VPN outage, for example) nobody can sign in, and a team that works on GitHub needs a separate provider. A fresh install is set up with a one-time code read from the logs, which is awkward to find. ADR-0006 listed "roles must be assigned inside Baluarte" as a reason to revisit it.

## Decision

- **Three ways in, one session.** OpenID Connect stays. Local accounts and GitHub sign-in are added. All three end in the same server-side session, per-workspace roles, CSRF checks and audit events.
- **Local accounts** are held by Baluarte: username, a scrypt password hash, and roles an administrator assigns per workspace. Lockout after five wrong passwords. When Require MFA is on they use Baluarte's built-in authenticator app. Require MFA becomes deployment-wide.
- **A built-in administrator** (`admin`, password `adminO123`) is created on a fresh install only. The password must be changed at the first sign-in. A banner and the compliance profile flag the account while it is enabled. It can be disabled or deleted.
- **The setup code is removed.** A fresh install is set up by signing in as `admin`.
- **GitHub sign-in** uses GitHub's OAuth web flow, identifies people by their GitHub user ID, admits members of one allowed organization, and maps its teams to roles, kept apart from identity provider groups.

## Consequences

- A deployment can always be reached without its identity provider, as long as a local administrator is kept. The last enabled local administrator cannot be removed while no other way in grants the administrator role.
- Every installation starts with the same known password. It is accepted once only, and the banner and compliance check stay until the account is disabled or deleted. Until the first sign-in, anyone who can reach the deployment can take it over; the quickstart says to sign in straight after starting it, and the evaluation setup listens on 127.0.0.1 only.
- Baluarte now stores password hashes, which become part of what backups protect. Hashes are never exported or returned by the API.
- Role changes for local accounts take effect at the next sign-in, as for providers. Disabling an account ends its sessions at once.
- GitHub sign-ins never prove a second factor, so Require MFA sends them through the built-in authenticator.

## Revisit when

Self-service password reset, self sign-up, GitHub Enterprise Server sign-in, or API tokens for non-browser clients are needed.
