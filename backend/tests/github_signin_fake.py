"""In-process GitHub for sign-in tests: the OAuth token endpoint and the few API calls sign-in
makes, served through httpx.MockTransport."""

import json
from typing import Any
from urllib.parse import parse_qs

import httpx

CLIENT_ID = "Iv-test-client"
CLIENT_SECRET = "github-client-secret-1"
ORGANIZATION = "acme-test"
CODE = "github-code-1"
TOKEN = "gho_test_token_1"


class FakeGitHub:
    def __init__(self) -> None:
        self.user: dict[str, Any] = {
            "id": 4242,
            "login": "octo-admin",
            "name": "Octo Admin",
            "email": None,
        }
        # None: not a member at all (404).
        self.membership: str | None = "active"
        # (organization, team slug)
        self.teams: list[tuple[str, str]] = [(ORGANIZATION, "platform-admins")]
        self.scope = "read:org"
        self.token_requests: list[dict[str, list[str]]] = []
        self.revoked: list[str] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        if url.host == "github.com" and url.path == "/login/oauth/access_token":
            return self._token(request)
        assert url.host == "api.github.com", url
        if request.method == "DELETE" and url.path == f"/applications/{CLIENT_ID}/token":
            self.revoked.append(json.loads(request.content)["access_token"])
            return httpx.Response(204)
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"message": "Bad credentials"})
        if url.path == "/user":
            return httpx.Response(200, json=self.user)
        if url.path.startswith("/user/memberships/orgs/"):
            organization = url.path.rsplit("/", 1)[1]
            if self.membership is None or organization != ORGANIZATION:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"state": self.membership})
        if url.path == "/user/teams":
            page = int(url.params.get("page", "1"))
            teams = [
                {"slug": slug, "organization": {"login": organization.upper()}}
                for organization, slug in self.teams
            ]
            return httpx.Response(200, json=teams if page == 1 else [])
        return httpx.Response(404, json={"message": "Not Found"})

    def _token(self, request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode())
        self.token_requests.append(form)
        valid = (
            form.get("client_id") == [CLIENT_ID]
            and form.get("client_secret") == [CLIENT_SECRET]
            and form.get("code") == [CODE]
            and bool(form.get("code_verifier"))
        )
        if not valid:
            return httpx.Response(200, json={"error": "bad_verification_code"})
        return httpx.Response(
            200, json={"access_token": TOKEN, "token_type": "bearer", "scope": self.scope}
        )
