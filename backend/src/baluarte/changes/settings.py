"""How change evidence is collected, stored in the ``change_evidence`` setting.

A project's change history starts at ``lookback_days``; nothing earlier is ever read, and a
shorter look-back does not remove history already collected. ``redeploy_days`` re-reads merged
merge requests so a later deployment is recorded. Changes are audited as
``settings.change_evidence_updated``.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from baluarte import audit
from baluarte.configuration.store import read_setting, write_setting

CHANGE_EVIDENCE = "change_evidence"

EnvironmentName = Annotated[str, Field(min_length=1, max_length=255)]


class ChangeEvidenceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    lookback_days: Annotated[int, Field(ge=1, le=730)] = 90
    redeploy_days: Annotated[int, Field(ge=1, le=30)] = 7
    production_environments: Annotated[
        list[EnvironmentName], Field(min_length=1, max_length=20)
    ] = ["production"]
    incident_labels: Annotated[list[EnvironmentName], Field(max_length=20)] = []

    @field_validator("production_environments")
    @classmethod
    def _distinct(cls, value: list[str]) -> list[str]:
        names = [name.strip() for name in value]
        if any(not name for name in names):
            raise ValueError("environment names cannot be blank")
        if len(set(names)) != len(names):
            raise ValueError("environment names must be distinct")
        return names

    @field_validator("incident_labels")
    @classmethod
    def _labels(cls, value: list[str]) -> list[str]:
        names = [name.strip() for name in value]
        if any(not name for name in names):
            raise ValueError("labels cannot be blank")
        if len(set(names)) != len(names):
            raise ValueError("labels must be distinct")
        return names


def load(db: Session) -> ChangeEvidenceSettings:
    """The stored settings, or the defaults; a stored value that no longer validates is ignored."""
    stored = read_setting(db, CHANGE_EVIDENCE)
    if stored is None:
        return ChangeEvidenceSettings()
    try:
        return ChangeEvidenceSettings.model_validate(stored)
    except ValidationError:
        return ChangeEvidenceSettings()


def save(db: Session, value: ChangeEvidenceSettings, actor: str) -> None:
    """Store and audit the settings. The caller commits."""
    previous = load(db)
    write_setting(db, CHANGE_EVIDENCE, value.model_dump(mode="json"), actor)
    audit.record(
        db,
        actor=actor,
        action="settings.change_evidence_updated",
        resource_type="setting",
        resource_id=CHANGE_EVIDENCE,
        details={"previous": previous.model_dump(mode="json"), **value.model_dump(mode="json")},
    )
