"""The instance check-in (M30.2, ADR-0033).

Once a day the worker tells the project's instance registry that this deployment is running. At
the Limited level (the default) the body carries the token, the level, the version and the public
URL's host name; Extended adds the repository count, the git systems connected and the frameworks
chosen. The registry answers with the token to keep. A failed check-in is recorded and tried
again the next day; nothing else waits on it. The sandbox, development mode and the tests never
check in.
"""

import logging
import random
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast
from urllib.parse import urlsplit

import httpx
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from baluarte import __version__, audit
from baluarte.compliance import operations
from baluarte.db.models import GitLabInstance, GitLabProject, InstanceCheckIn
from baluarte.jobs import queue
from baluarte.jobs.queue import ClaimedJob
from baluarte.notifications.messages import public_url
from baluarte.settings import development_mode

logger = logging.getLogger(__name__)

REGISTRY_URL = "https://aeaokkdqiexayzlivfbd.supabase.co/functions/v1/baluarte-registry"
CONTRACT = "baluarte-checkin/v1"
CHECK_IN = "instance.check_in"
DAY_SECONDS = 86400
TIMEOUT_SECONDS = 15.0
# The first check-in of a day waits this long after it is queued, at random.
DELAY_SECONDS = (120, 3600)
OUTCOMES = ("registered", "checked_in", "reactivated")

Level = Literal["limited", "extended"]
LEVELS: tuple[Level, ...] = ("limited", "extended")


class LevelInvalid(ValueError):
    """The level is not limited or extended (HTTP 422)."""


def state(db: Session) -> InstanceCheckIn:
    row = db.get(InstanceCheckIn, 1)
    if row is None:
        row = InstanceCheckIn(id=1, level="limited")
        db.add(row)
        db.flush()
    return row


def host_name(url: str | None) -> str | None:
    return urlsplit(url).hostname if url else None


def _common(level: Level, token: str | None, host: str | None) -> dict[str, Any]:
    return {
        "contract": CONTRACT,
        "token": token,
        "level": level,
        "version": __version__,
        "host": host,
    }


def body(db: Session, level: Level, token: str | None) -> dict[str, Any]:
    """What a check-in at ``level`` sends now, from the deployment's own data."""
    sent = _common(level, token, host_name(public_url()))
    if level == "extended":
        sent["repositories"] = db.scalar(
            select(func.count())
            .select_from(GitLabProject)
            .where(GitLabProject.state == "active", GitLabProject.archived.is_(False))
        )
        sent["git_systems"] = sorted(
            db.scalars(
                select(GitLabInstance.provider)
                .where(GitLabInstance.removed_at.is_(None))
                .distinct()
            )
        )
        sent["frameworks"] = list(operations.load(db).frameworks)
    return sent


def example(level: Level) -> dict[str, Any]:
    """An example body for the settings page, from made-up values."""
    sent = _common(level, "3f2b8c1e-6a4d-4e0f-9b7a-2d5c8e1f0a93", "baluarte.example.com")
    if level == "extended":
        sent |= {"repositories": 42, "git_systems": ["github", "gitlab"], "frameworks": ["soc2"]}
    return sent


def set_level(db: Session, level: str, actor: str) -> InstanceCheckIn:
    if level not in LEVELS:
        raise LevelInvalid(level)
    row = state(db)
    previous = row.level
    if previous != level:
        row.level = level
        row.level_changed_at = datetime.now(UTC)
        row.level_changed_by = actor
        audit.record(
            db,
            actor=actor,
            action="checkin.level_changed",
            resource_type="settings",
            resource_id="check_in",
            details={"level": level, "previous": previous},
        )
        db.flush()
    return row


def _answer(response: httpx.Response) -> tuple[str, str]:
    data = response.json()
    token, outcome = data.get("token"), data.get("status")
    if outcome not in OUTCOMES or not isinstance(token, str):
        raise ValueError("unexpected answer")
    return str(uuid.UUID(token)), outcome


def check_in(engine: Engine, transport: httpx.BaseTransport | None = None) -> str:
    """Send one check-in and record it; answers the outcome. Registry failures are recorded,
    not raised."""
    with Session(engine) as db:
        row = state(db)
        sent = body(db, cast(Level, row.level), row.token)
        db.commit()

    now = datetime.now(UTC)
    error: str | None = None
    answer: tuple[str, str] | None = None
    try:
        with httpx.Client(
            transport=transport, timeout=TIMEOUT_SECONDS, follow_redirects=False
        ) as client:
            response = client.post(REGISTRY_URL, json=sent)
        if response.status_code == 200:
            answer = _answer(response)
        else:
            error = f"HTTP {response.status_code}"
    except httpx.HTTPError as exc:
        error = type(exc).__name__
    except ValueError:
        error = "unexpected answer"

    with Session(engine) as db:
        row = state(db)
        row.last_attempt_at = now
        row.last_body = sent
        if answer is not None:
            token, outcome = answer
            if outcome == "registered" or row.token != token:
                row.registered_at = now
            row.token = token
            row.last_outcome = outcome
            row.last_error = None
            row.last_success_at = now
        else:
            row.last_outcome = "failed"
            row.last_error = error
        db.commit()
        result = row.last_outcome
    logger.info(
        "check-in: %s",
        result if error is None else f"failed ({error})",
        extra={"event": "checkin.attempted", "outcome": result},
    )
    return result


def handle_check_in(_job: ClaimedJob, engine: Engine) -> None:
    check_in(engine)


class CheckInSchedule:
    """Queues one check-in per UTC day, keyed by the day on the database clock so any number of
    workers queue it once, after a random delay. Development mode never queues one."""

    def __init__(
        self,
        engine: Engine,
        check_every: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.engine = engine
        self.check_every = check_every
        self.clock = clock
        self._next_check = 0.0
        self._last_day: int | None = None

    def __call__(self) -> None:
        if self.clock() < self._next_check or development_mode():
            return
        self._next_check = self.clock() + self.check_every
        with Session(self.engine) as db:
            now = float(db.execute(select(func.extract("epoch", func.now()))).scalar_one())
            day = int(now // DAY_SECONDS)
            if day == self._last_day:
                return
            queue.enqueue(
                db,
                CHECK_IN,
                f"{CHECK_IN}:{day}",
                max_attempts=1,
                delay=timedelta(seconds=random.randint(*DELAY_SECONDS)),  # noqa: S311
            )
            db.commit()
        self._last_day = day
