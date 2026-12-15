"""What the change set appliers for GitLab and GitHub share: a setting as read now, and the
writes that change it."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from baluarte.integrations.gitlab.writer import WriteResult


@dataclass(frozen=True)
class Live:
    """A setting as the provider shows it now; ``problem`` when the change no longer applies."""

    value: Any = None
    detail: dict[str, Any] = field(default_factory=dict)
    problem: str | None = None


@dataclass(frozen=True)
class Manual:
    message: str


# One write, or several sent in order (stopping at the first refused).
Write = Callable[[], WriteResult | list[WriteResult]]
