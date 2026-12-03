"""The sandbox: a separate deployment of fictional data (roadmap M20, docs/SANDBOX.md).

Two guards keep it apart from live data, and both must hold:

- ``BALUARTE_SANDBOX=true`` in the deployment's environment turns sandbox mode on;
- the database's ``deployment_environment`` row says ``sandbox``. It is set once, while the
  database is empty, and a trigger refuses any later change.

The API and worker refuse to serve when the two disagree. In sandbox mode nothing leaves the
deployment: provider connections, collection, provider writes, notifications, audit shipping,
incoming webhooks, evidence link checks and OIDC sign-in are refused, and every HTTP request
Baluarte itself would send fails before it is made.
"""

import logging
from typing import Any, Literal

import httpx
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from baluarte.db.models import DeploymentEnvironment
from baluarte.settings import ConfigurationError, env

logger = logging.getLogger(__name__)

SANDBOX = "BALUARTE_SANDBOX"
LIVE = "live"
SANDBOX_ENVIRONMENT = "sandbox"
BANNER = "Sandbox: fictional data, not connected to any provider"


class SandboxRefused(RuntimeError):
    """Something that would leave the deployment, or touch real accounts, was asked for in the
    sandbox."""

    def __init__(self, what: str) -> None:
        super().__init__(f"{what} is not available in the sandbox")
        self.what = what


def sandbox_mode() -> bool:
    """Whether the deployment's environment sets ``BALUARTE_SANDBOX=true``."""
    raw = env(SANDBOX).lower()
    if raw in ("", "false"):
        return False
    if raw == "true":
        return True
    raise ConfigurationError(f"{SANDBOX} must be true or false")


Environment = Literal["live", "sandbox"]


def environment_name() -> Environment:
    """``sandbox`` or ``live``, from the deployment's setting."""
    return "sandbox" if sandbox_mode() else "live"


def manifest_mark() -> dict[str, str]:
    """``{"environment": "sandbox"}`` for an export manifest made in the sandbox, so its output
    can never pass as evidence from a live deployment; nothing for a live one, whose manifests
    are unchanged."""
    return {"environment": SANDBOX_ENVIRONMENT} if sandbox_mode() else {}


def refuse(what: str) -> None:
    """Raise ``SandboxRefused`` for ``what`` in sandbox mode; do nothing otherwise."""
    if sandbox_mode():
        raise SandboxRefused(what)


def refuse_network(what: str, transport: httpx.BaseTransport | None) -> None:
    """``refuse``, unless ``transport`` answers in-process (``httpx.MockTransport``): the sandbox
    seed collects from its fictional providers that way, and nothing leaves the process."""
    if not isinstance(transport, httpx.MockTransport):
        refuse(what)


def database_environment(db: Session) -> str:
    """What the database says it holds: ``live`` or ``sandbox``."""
    return db.scalars(select(DeploymentEnvironment.environment)).one()


def check(db: Session) -> None:
    """Raise ConfigurationError unless the setting and the database agree."""
    held = database_environment(db)
    wanted = environment_name()
    if held != wanted:
        if wanted == SANDBOX_ENVIRONMENT:
            raise ConfigurationError(
                f"{SANDBOX}=true, but this database holds live data; the sandbox needs its own "
                "database, marked by the sandbox seed"
            )
        raise ConfigurationError(
            f"this database holds sandbox data; set {SANDBOX}=true or use a live database"
        )


def mark_sandbox(db: Session) -> None:
    """Mark an empty database as the sandbox's. The database refuses it once it holds users,
    connections, people or audit events, and refuses any change after it."""
    if not sandbox_mode():
        raise ConfigurationError(f"only a deployment with {SANDBOX}=true marks a sandbox")
    if database_environment(db) == SANDBOX_ENVIRONMENT:
        return
    db.execute(
        update(DeploymentEnvironment)
        .where(DeploymentEnvironment.id == 1)
        .values(environment=SANDBOX_ENVIRONMENT)
    )


class EnvironmentGate:
    """Whether this process may serve: the setting and the database's mark are compared until
    they have agreed once for that database and setting.

    A mismatch refuses until it is fixed. A database that cannot be reached is not compared:
    the request goes on, and anything that needs the database fails on its own; the check runs
    again on the next request."""

    def __init__(self) -> None:
        self._passed: set[tuple[int, str]] = set()
        self.reason: str | None = None

    def open(self, engine: Engine) -> bool:
        key = (id(engine), environment_name())
        if key in self._passed:
            return True
        try:
            with Session(engine) as db:
                check(db)
        except ConfigurationError as exc:
            if self.reason != str(exc):
                logger.error("environment: %s", exc)
            self.reason = str(exc)
            return False
        except SQLAlchemyError as exc:
            logger.warning("environment: not checked yet (%s)", type(exc).__name__)
            return True
        self._passed.add(key)
        self.reason = None
        return True


def _refuse_request(*_args: Any, **_kwargs: Any) -> Any:
    raise SandboxRefused("an outbound request")


_installed = False


def install_outbound_guard() -> None:
    """In sandbox mode, make every HTTP request Baluarte sends fail before it leaves the process.

    The explicit refusals give each feature its own message; this catches anything they miss.
    Transports supplied directly (tests' mock transports) are not affected."""
    global _installed
    if _installed or not sandbox_mode():
        return
    httpx.HTTPTransport.handle_request = _refuse_request  # type: ignore[method-assign]
    httpx.AsyncHTTPTransport.handle_async_request = _refuse_request  # type: ignore[method-assign]
    _installed = True
