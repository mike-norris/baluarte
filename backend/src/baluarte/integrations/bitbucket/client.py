"""The Bitbucket Cloud REST client (docs/BITBUCKET_INTEGRATION.md, ADR-0034).

Every request is a GET, whatever the token's scopes allow: Baluarte never writes to Bitbucket. It
authenticates with the account's e-mail address and an Atlassian API token over HTTP Basic. A
rate-limit wait longer than ``max_wait_seconds`` is not slept through: it fails as
``RateLimited`` and the job retries later. Redirects are not followed. Errors use the GitLab
client's classes so shared discovery treats every provider alike.
"""

import hashlib
import logging
import re
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlsplit

import httpx

from baluarte import __version__
from baluarte.integrations.gitlab.client import (
    Forbidden,
    GitLabError,
    InvalidResponse,
    NotFound,
    RateLimited,
    ServerError,
    TlsError,
    Unauthorized,
    Unreachable,
    _is_tls_failure,
)
from baluarte.sandbox import refuse_network

logger = logging.getLogger(__name__)

API_URL = "https://api.bitbucket.org/2.0"
WEB_HOST = "bitbucket.org"
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 1.0
RATE_LIMIT_WAIT_SECONDS = 60.0
MAX_WAIT_SECONDS = 300.0
PAGE_SIZE = 100
# Pull request listings and activity refuse a larger page: ``400 Invalid pagelen``.
PULL_REQUEST_PAGE_SIZE = 50
WORKSPACE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,61}$")

__all__ = [
    "API_URL",
    "BitbucketClient",
    "Credential",
    "connection_url",
    "provider_id",
    "workspace_of",
]


def workspace_of(url: str) -> str:
    """The workspace slug of ``https://bitbucket.org/<workspace>``; ValueError for anything else."""
    parts = urlsplit(url.strip())
    path = [p for p in parts.path.split("/") if p]
    if parts.scheme != "https" or (parts.hostname or "").lower() != WEB_HOST or len(path) != 1:
        raise ValueError("A Bitbucket connection URL is https://bitbucket.org/<workspace>")
    slug = path[0].lower()
    if not WORKSPACE.match(slug):
        raise ValueError("Not a Bitbucket workspace slug")
    return slug


def connection_url(workspace: str) -> str:
    return f"https://{WEB_HOST}/{workspace_of(f'https://{WEB_HOST}/{workspace.strip()}')}"


def provider_id(value: Any) -> int | None:
    """A stable positive ID for a Bitbucket UUID (``{…}``), which has no numeric IDs.

    At most 53 bits, so JavaScript reads it exactly.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = uuid.UUID(value.strip("{}"))
    except ValueError:
        return None
    return int.from_bytes(hashlib.sha256(parsed.bytes).digest()[:7], "big") >> 3


class Credential:
    """The account's e-mail address and API token, sealed together as ``email:token``."""

    def __init__(self, email: str, token: str) -> None:
        if not email.strip() or "@" not in email or ":" in email:
            raise ValueError("A Bitbucket connection needs the account's e-mail address")
        if not token.strip():
            raise ValueError("A Bitbucket connection needs an API token")
        self.email = email.strip()
        self.token = token.strip()

    def sealed(self) -> str:
        return f"{self.email}:{self.token}"

    @classmethod
    def unsealed(cls, value: str) -> "Credential":
        email, _, token = value.partition(":")
        return cls(email, token)


def _json(response: httpx.Response, endpoint: str) -> Any:
    try:
        return response.json()
    except ValueError as error:
        raise InvalidResponse(f"{endpoint}: the response is not JSON") from error


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    raw = error.get("message") if isinstance(error, dict) else None
    return raw[:200] if isinstance(raw, str) else ""


def _raise_for(response: httpx.Response, endpoint: str) -> None:
    status = response.status_code
    if 200 <= status < 300:
        return
    detail = _message(response)
    text = f"Bitbucket answered {status} for {endpoint}" + (f": {detail}" if detail else "")
    if 300 <= status < 400:
        raise InvalidResponse(f"Bitbucket redirected {endpoint} ({status}); not followed", status)
    if status == 401:
        raise Unauthorized(text, status)
    if status == 429:
        raise RateLimited(text, status)
    if status == 403:
        raise Forbidden(text, status)
    if status == 404:
        raise NotFound(text, status)
    if status >= 500:
        raise ServerError(text, status)
    raise GitLabError(text, status)


class BitbucketClient:
    def __init__(
        self,
        credential: Credential,
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_wait_seconds: float = MAX_WAIT_SECONDS,
    ) -> None:
        refuse_network("Bitbucket collection", transport)
        self._sleep = sleep
        self._max_wait = max_wait_seconds
        self._http = httpx.Client(
            base_url=API_URL,
            auth=httpx.BasicAuth(credential.email, credential.token),
            headers={"Accept": "application/json", "User-Agent": f"baluarte/{__version__}"},
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "BitbucketClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _wait_for(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("retry-after", "")
        if retry_after.isdigit():
            return float(retry_after)
        return float(RATE_LIMIT_WAIT_SECONDS * 2 ** (attempt - 1))

    def get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        """GET ``path`` (relative to the API, or a next-page URL on it); a 2xx response."""
        if path.startswith("http") and not path.startswith(API_URL + "/"):
            raise InvalidResponse("a next-page link pointed away from the Bitbucket API")
        endpoint = path.removeprefix(API_URL).split("?", 1)[0]
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as error:
                if _is_tls_failure(error):
                    raise TlsError("TLS verification failed for api.bitbucket.org") from error
                if attempt == MAX_ATTEMPTS:
                    raise Unreachable(
                        f"could not reach Bitbucket ({type(error).__name__}) after {attempt} "
                        "attempts"
                    ) from error
                self._sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
                continue
            if response.status_code == 429 and attempt < MAX_ATTEMPTS:
                wait = self._wait_for(response, attempt)
                if wait > self._max_wait:
                    _raise_for(response, endpoint)
                logger.warning("bitbucket: GET %s rate limited; waiting %.0fs", endpoint, wait)
                self._sleep(wait)
                continue
            if response.status_code >= 500 and attempt < MAX_ATTEMPTS:
                self._sleep(BACKOFF_SECONDS * 2 ** (attempt - 1))
                continue
            _raise_for(response, endpoint)
            return response
        raise AssertionError("unreachable")  # pragma: no cover

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return _json(self.get(path, params), path)

    def paginate(
        self, path: str, params: dict[str, Any] | None = None, page_size: int = PAGE_SIZE
    ) -> Iterator[list[Any]]:
        """Each page's ``values`` of a list endpoint, following the body's ``next`` link."""
        next_path: str | None = path
        query: dict[str, Any] | None = {"pagelen": page_size, **(params or {})}
        while next_path is not None:
            page = self.get_json(next_path, query)
            values = page.get("values") if isinstance(page, dict) else None
            if not isinstance(values, list):
                raise InvalidResponse(f"{path}: expected a page of values")
            yield values
            following = page.get("next")
            next_path = following if isinstance(following, str) else None
            # A next-page link carries its own query.
            query = None
