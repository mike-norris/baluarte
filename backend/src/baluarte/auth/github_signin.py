"""GitHub sign-in (docs/SIGN_IN.md): GitHub's OAuth web flow on github.com.

Only members of one organization can sign in, and roles come from that organization's teams,
as they come from identity provider groups. A person is identified by their GitHub user ID,
never by their login, which can change. The access token is used once, to read who the person
is and which teams they are in, then revoked.
"""

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlencode

import httpx

from baluarte.auth.oidc import code_challenge
from baluarte.auth.roles import Role
from baluarte.settings import ConfigurationError, env, read_secret

logger = logging.getLogger(__name__)

ISSUER = "https://github.com"
CALLBACK_PATH = "/api/v1/auth/github/callback"
# Enough to read the person's organization membership and teams, and nothing else.
SCOPE = "read:org"
AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"  # noqa: S105
API_URL = "https://api.github.com"
TIMEOUT = httpx.Timeout(10.0)
MAX_TEAM_PAGES = 10

CLIENT_ID_ENV = "BALUARTE_GITHUB_SIGNIN_CLIENT_ID"
CLIENT_SECRET_ENV = "BALUARTE_GITHUB_SIGNIN_CLIENT_SECRET"  # noqa: S105
ORGANIZATION_ENV = "BALUARTE_GITHUB_SIGNIN_ORGANIZATION"
TEAM_VARIABLES = {
    Role.ADMIN: "BALUARTE_GITHUB_SIGNIN_ADMIN_TEAMS",
    Role.ANALYST: "BALUARTE_GITHUB_SIGNIN_ANALYST_TEAMS",
    Role.AUDITOR: "BALUARTE_GITHUB_SIGNIN_AUDITOR_TEAMS",
    Role.MANAGER: "BALUARTE_GITHUB_SIGNIN_MANAGER_TEAMS",
    Role.FINANCE: "BALUARTE_GITHUB_SIGNIN_FINANCE_TEAMS",
}

# What to call each value in an error, for settings entered in the web UI.
FIELD_NAMES = {"client_id": "client_id", "organization": "organization"} | {
    role.value: f"{role.value}_teams" for role in Role
}

_ORGANIZATION = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_TEAM = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,99}$")


@dataclass(frozen=True)
class GitHubSignInSettings:
    client_id: str
    client_secret: str | None = field(repr=False)
    # The organization's login, lower case: GitHub compares logins without case.
    organization: str
    team_roles: dict[Role, frozenset[str]]
    source: Literal["deployment", "database"] = "deployment"

    @property
    def ready(self) -> bool:
        """Whether people can sign in: GitHub needs the client secret to complete sign-in."""
        return self.client_secret is not None

    @property
    def admin_teams(self) -> bool:
        return bool(self.team_roles.get(Role.ADMIN))


def team_list(raw: Iterable[str], name: str) -> frozenset[str]:
    """Team slugs, as GitHub shows them in a team's URL; names are lower-cased."""
    teams = frozenset(team.strip().lower() for team in raw if team.strip())
    if len(teams) > 100 or any(not _TEAM.match(team) for team in teams):
        raise ConfigurationError(f"{name} must be up to 100 team slugs, such as baluarte-admins")
    return teams


def checked_settings(
    *,
    client_id: str,
    client_secret: str | None,
    organization: str,
    teams: Mapping[Role, Iterable[str]],
    names: Mapping[str, str],
    source: Literal["deployment", "database"],
) -> GitHubSignInSettings:
    """Check settings from the environment or the web UI; ``names`` says what to call each
    value in an error."""
    if not client_id.strip() or len(client_id.strip()) > 255:
        raise ConfigurationError(f"{names['client_id']} must be the OAuth App's client ID")
    if not _ORGANIZATION.match(organization.strip()):
        raise ConfigurationError(f"{names['organization']} must be a GitHub organization's login")
    team_roles = {
        role: team_list(teams.get(role, ()), names[role.value]) for role in TEAM_VARIABLES
    }
    if not any(team_roles.values()):
        raise ConfigurationError("Map at least one team to a role, or nobody can sign in")
    return GitHubSignInSettings(
        client_id=client_id.strip(),
        client_secret=client_secret,
        organization=organization.strip().lower(),
        team_roles=team_roles,
        source=source,
    )


def deployment_github_signin_present() -> bool:
    """Whether the environment configures GitHub sign-in, even partially (and so wins over the
    web UI)."""
    return any(env(name) for name in (CLIENT_ID_ENV, ORGANIZATION_ENV, *TEAM_VARIABLES.values()))


def load_deployment_github_signin() -> GitHubSignInSettings | None:
    if not deployment_github_signin_present():
        return None
    missing = [name for name in (CLIENT_ID_ENV, ORGANIZATION_ENV) if not env(name)]
    if missing:
        raise ConfigurationError(f"GitHub sign-in is partially configured; missing {missing[0]}")
    return checked_settings(
        client_id=env(CLIENT_ID_ENV),
        client_secret=read_secret(CLIENT_SECRET_ENV, required=True),
        organization=env(ORGANIZATION_ENV),
        teams={role: env(name).split(",") for role, name in TEAM_VARIABLES.items()},
        names={
            "client_id": CLIENT_ID_ENV,
            "organization": ORGANIZATION_ENV,
            **{role.value: name for role, name in TEAM_VARIABLES.items()},
        },
        source="deployment",
    )


def redirect_uri(public_url: str) -> str:
    return public_url + CALLBACK_PATH


class GitHubSignInError(Exception):
    """Sign-in could not be completed; ``reason`` is recorded in the audit trail."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class GitHubUser:
    id: int
    login: str
    name: str | None
    email: str | None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


class GitHubSignInClient:
    def __init__(self, settings: GitHubSignInSettings, http: httpx.Client) -> None:
        self._settings = settings
        self._http = http

    def authorization_url(self, state: str, verifier: str, callback: str) -> str:
        query = {
            "client_id": self._settings.client_id,
            "redirect_uri": callback,
            "scope": SCOPE,
            "state": state,
            "code_challenge": code_challenge(verifier),
            "code_challenge_method": "S256",
            "allow_signup": "false",
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def _request(self, method: str, url: str, reason: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise GitHubSignInError(f"{reason}_unreachable") from exc

    def _api(self, token: str, path: str, reason: str, **params: Any) -> httpx.Response:
        return self._request(
            "GET",
            API_URL + path,
            reason,
            params=params,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    def exchange_code(self, code: str, verifier: str, callback: str) -> str:
        """The access token for a code from the callback."""
        if self._settings.client_secret is None:
            raise GitHubSignInError("client_secret_missing")
        response = self._request(
            "POST",
            TOKEN_URL,
            "token",
            data={
                "client_id": self._settings.client_id,
                "client_secret": self._settings.client_secret,
                "code": code,
                "redirect_uri": callback,
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
        try:
            body = response.json()
        except ValueError as exc:
            raise GitHubSignInError("token_invalid_response") from exc
        if response.status_code != 200 or not isinstance(body, dict):
            raise GitHubSignInError(f"token_http_{response.status_code}")
        if "error" in body:
            error = _text(body.get("error")) or "unknown"
            raise GitHubSignInError(f"token_error:{error[:64]}")
        token = _text(body.get("access_token"))
        if token is None:
            raise GitHubSignInError("token_missing")
        if SCOPE not in str(body.get("scope", "")).split(","):
            raise GitHubSignInError("scope_not_granted")
        return token

    def user(self, token: str) -> GitHubUser:
        response = self._api(token, "/user", "user")
        body = response.json() if response.status_code == 200 else None
        if not isinstance(body, dict) or not isinstance(body.get("id"), int):
            raise GitHubSignInError(f"user_http_{response.status_code}")
        login = _text(body.get("login"))
        if login is None:
            raise GitHubSignInError("user_without_login")
        return GitHubUser(
            id=body["id"],
            login=login,
            name=_text(body.get("name")),
            email=_text(body.get("email")),
        )

    def member(self, token: str) -> bool:
        """Whether the person is an active member of the allowed organization."""
        organization = self._settings.organization
        response = self._api(token, f"/user/memberships/orgs/{organization}", "membership")
        if response.status_code in (403, 404):
            return False
        if response.status_code != 200:
            raise GitHubSignInError(f"membership_http_{response.status_code}")
        body = response.json()
        return isinstance(body, dict) and body.get("state") == "active"

    def teams(self, token: str) -> frozenset[str]:
        """The slugs of the person's teams in the allowed organization."""
        found: set[str] = set()
        for page in range(1, MAX_TEAM_PAGES + 1):
            response = self._api(token, "/user/teams", "teams", per_page=100, page=page)
            if response.status_code != 200:
                raise GitHubSignInError(f"teams_http_{response.status_code}")
            body = response.json()
            if not isinstance(body, list):
                raise GitHubSignInError("teams_invalid_response")
            for team in body:
                if not isinstance(team, dict):
                    continue
                organization = team.get("organization")
                login = organization.get("login") if isinstance(organization, dict) else None
                slug = team.get("slug")
                if (
                    isinstance(login, str)
                    and login.lower() == self._settings.organization
                    and isinstance(slug, str)
                ):
                    found.add(slug.lower())
            if len(body) < 100:
                break
        return frozenset(found)

    def revoke(self, token: str) -> None:
        """Revoke the access token; Baluarte keeps no GitHub token. Failures are only logged."""
        if self._settings.client_secret is None:
            return
        try:
            response = self._http.request(
                "DELETE",
                f"{API_URL}/applications/{self._settings.client_id}/token",
                json={"access_token": token},
                auth=(self._settings.client_id, self._settings.client_secret),
                headers={"Accept": "application/vnd.github+json"},
            )
        except httpx.HTTPError as exc:
            logger.warning("auth: GitHub token not revoked (%s)", type(exc).__name__)
            return
        if response.status_code != 204:
            logger.warning("auth: GitHub token not revoked (HTTP %s)", response.status_code)
