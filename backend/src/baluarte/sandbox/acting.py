"""The sandbox's personas, acting through the API in-process (roadmap M20.2).

The seed records what people decide (owners, exceptions, evidence, assessments, change sets) the
way people do: each persona signs in and calls the same routes the web app calls, so permissions,
separation of duties, validation and the audit trail apply as they would to anyone. Requests go
to the application object itself through httpx's ASGI transport; nothing listens on a port and
nothing leaves the process.
"""

import asyncio
from typing import Any

import httpx
from fastapi import FastAPI

from baluarte.api.v1.sandbox import SANDBOX_HEADER
from baluarte.sandbox.personas import DEFAULT_URL


class ActingRefused(RuntimeError):
    """The API refused a seed request; the seed stops rather than leave half a story."""


class _Client:
    """A synchronous face on an ``httpx.AsyncClient`` that calls the application in-process. The
    seed is synchronous; each request runs to completion on one private event loop."""

    def __init__(self, app: FastAPI, base_url: str) -> None:
        self._loop = asyncio.new_event_loop()
        self._client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base_url, follow_redirects=False
        )

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        return self._loop.run_until_complete(self._client.request(method, url, **kwargs))

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def close(self) -> None:
        self._loop.run_until_complete(self._client.aclose())
        self._loop.close()


class Acting:
    """One persona's signed-in session at a time."""

    def __init__(self, app: FastAPI, base_url: str = DEFAULT_URL) -> None:
        self.http = _Client(app, base_url)
        self.persona: str | None = None
        self.csrf = ""
        self.user_ids: dict[str, int] = {}

    def as_(self, persona: str) -> "Acting":
        if persona != self.persona:
            signed = self.http.post(
                "/api/v1/auth/sandbox/sign-in",
                json={"persona": persona},
                headers={SANDBOX_HEADER: "1"},
            )
            self._check("sign in", signed)
            me = self.http.get("/api/v1/auth/me")
            self._check("me", me)
            self.csrf = me.json()["csrf_token"]
            self.user_ids[persona] = me.json()["user_id"]
            self.persona = persona
        return self

    def close(self) -> None:
        self.http.close()

    def _check(self, what: str, response: httpx.Response) -> None:
        if response.status_code >= 300:
            raise ActingRefused(
                f"{self.persona or 'anonymous'}: {what} answered {response.status_code}: "
                f"{response.text[:500]}"
            )

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        connection: int | None = None,
        content: bytes | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        headers = {"X-CSRF-Token": self.csrf}
        if connection is not None:
            headers["X-Baluarte-Connection"] = str(connection)
        response = self.http.request(
            method,
            "/api/v1" + path,
            json=body if content is None else None,
            content=content,
            headers=headers,
            params=params,
        )
        self._check(f"{method} {path}", response)
        return response.json() if response.content else None

    def get(self, path: str, *, connection: int | None = None, **params: Any) -> Any:
        headers = {"X-Baluarte-Connection": str(connection)} if connection is not None else {}
        response = self.http.get("/api/v1" + path, params=params, headers=headers)
        self._check(f"GET {path}", response)
        return response.json()
