"""Scoped evidence export: one JSON document, or a ZIP of CSV files (BAL-027).

An export is read in one ``REPEATABLE READ``, read-only transaction, so every section describes
the same moment even while collection and evaluation keep running. Rows are read in pages and
written as they are read, so memory stays bounded; a scope larger than ``MAX_ROWS`` is refused
before anything is sent.

Sections, in this order (each later section only references rows of earlier ones):

- ``inventory``: projects in scope, as the inventory holds them now, including projects out of
  monitoring scope (``baluarte.scope``), flagged with the exclusion that covers them. Every
  later section leaves those projects out.
- ``evaluations``: stored rule results. Without a time window, the latest result of each
  project, policy and rule; with one, every result evaluated inside it.
- ``findings``: findings in scope, with the observation their latest evaluation judged.
- ``observations``: every observation the exported evaluations and findings reference, with
  ``digest_valid`` recomputed now.
- ``policies``: every policy version the exported evaluations and findings reference.
- ``exceptions``: policy exceptions in scope (by project, group, policy, rule and time window;
  outcome and finding state do not narrow them), plus every exception an exported evaluation or
  finding references. ``effective_state`` counts a requested or approved exception past its
  expiry as expired, as the API does. People appear only as ``user:<id>``.
- ``collection_errors``: projects and groups in scope that are missing, inaccessible or carry a
  collection error. Unknown state is exported, never dropped.
- ``collection_runs``: collection and evaluation runs (all started inside the time window, or
  the latest finished run of each kind).
- ``time_entries``: only with ``include_people``: time logged per person in monitored projects
  of the scope (and of the requester's manager scope), spent inside the time window. Never the
  summary written with a log.

Every export ends with a manifest (BAL-028, :mod:`baluarte.evidence.manifest`): the hash and row
count of every file (ZIP) or section (JSON), the policy versions, observation digest results,
collection errors, freshness and limitations. A ZIP ends with ``manifest.json`` and then
``SHA256SUMS``.

Nothing here exports credentials: observation payloads are already an allowlist of normalized
fields, every other text value passes through the log redactor, and a payload that would need
redacting is withheld (with its digest and ``digest_valid`` still exported) rather than altered.
"""

import csv
import hashlib
import io
import json
import textwrap
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt, model_validator
from sqlalchemy import ColumnElement, Engine, and_, case, exists, func, or_, select, text
from sqlalchemy.orm import aliased

from baluarte import __version__, tags
from baluarte.audit import details_digest
from baluarte.compliance.catalogue import FrameworkId
from baluarte.compliance.posture import operations_summary
from baluarte.controls import catalogue as control_catalogue
from baluarte.controls.posture import effective as effective_mapping
from baluarte.controls.posture import mapping_summary
from baluarte.db.models import (
    CollectionRun,
    Evaluation,
    EvaluationRun,
    Finding,
    GitLabGroup,
    GitLabInstance,
    GitLabProject,
    Observation,
    Policy,
    PolicyException,
    ScopeExclusion,
    TimeEntry,
    Timesheet,
    TimesheetLine,
)
from baluarte.evidence import manifest
from baluarte.evidence.observations import verify
from baluarte.integrations.gitlab import freshness as collection_freshness
from baluarte.integrations.gitlab.settings import GitLabSettings
from baluarte.logs import redact_value
from baluarte.policy import changes as policy_changes
from baluarte.policy.evaluation import freshness as evaluation_freshness
from baluarte.policy.exceptions import effective_state
from baluarte.scope.exclusions import coverage, justification_sha256
from baluarte.workspaces import scoped_session

# v2 (exceptions): adds the exceptions section and exception_id on evaluations and findings.
# v3 (monitoring scope): adds monitoring_excluded, exclusion_id and excluded_via to inventory;
# projects out of monitoring scope are left out of every other section.
# v4 (change evidence): adds observation_ids and evidence_digest to evaluations.
# v5 (manager space): adds tags to inventory, and the time_entries section with include_people.
# v6 (time capture): adds the timesheets and timesheet_lines sections with include_people.
FORMAT = "baluarte.evidence-export/v6"
MAX_ROWS = 100_000
PAGE = 500

ExportFormat = Literal["json", "csv"]
Outcome = Literal["pass", "fail", "unknown", "unsupported", "excepted"]
FindingState = Literal["open", "resolved", "excepted"]

# Cells a spreadsheet would read as a formula; such cells are prefixed with an apostrophe.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
# A fixed timestamp for ZIP entries, so the same evidence gives the same bytes.
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

README = """Baluarte evidence export
========================

Export ID:     {export_id}
Generated at:  {generated_at} (database clock, UTC)
GitLab:        {instance}
Format:        {format}
Scope:         {scope}

Population
----------
{population}

Files
-----
export.json            Export metadata: scope and the collection and evaluation freshness at
                       export time. Read results together with freshness: an old pass is not
                       current compliance.
inventory.csv          Projects in scope, as the inventory holds them at export time.
                       monitoring_excluded marks projects taken out of monitoring scope
                       (exclusion_id, excluded_via say how); the other files leave them out.
                       tags lists the project's Baluarte tags as key=value, separated by ;.
evaluations.csv        Stored rule results. Without a time window, the latest result of each
                       project, policy and rule; with one, every result evaluated inside it.
findings.csv           Findings in scope and the observation their latest evaluation judged.
observations.jsonl     The evidence the exported evaluations and findings reference, one JSON
                       object per line. digest_valid recomputes the SHA-256 of the payload's
                       canonical JSON now; false means the stored payload no longer matches.
policies.csv           The exact policy versions referenced, with their YAML and its digest.
exceptions.csv         Policy exceptions in scope and those the results reference. An
                       excepted result is a waived failure, not a pass. effective_state counts
                       an exception past its expiry as expired. People appear as user:<id>.
collection_errors.csv  Projects and groups in scope that are missing, inaccessible or failed to
                       collect. Unknown state is listed here, never dropped.
collection_runs.csv    Collection and evaluation runs for the window (or the latest of each).
time_entries.csv       Only when requested with include_people: time logged in GitLab per
                       person. Effort data, not evidence of compliance.
timesheets.csv         Only with include_people: every submitted version of the timesheets
                       in reach (every person for an administrator, else the people the
                       requester approves) whose period overlaps the window: its state, who
                       decided it and as what, and its digest. People appear as user:<id>
                       or by person_id.
timesheet_lines.jsonl  Only with include_people: each version's lines as submitted, each with
                       its digest; baluarte-verify-export recomputes the line digests and each
                       timesheet's digest from them.
manifest.json          Every file above with its SHA-256 and row count, the policy versions,
                       observation digest results, collection errors, freshness and these
                       limitations. Its own SHA-256 (of its canonical JSON) is in the
                       evidence.export_completed audit event.
SHA256SUMS             SHA-256 of every file, including manifest.json; check with
                       sha256sum -c SHA256SUMS, or run baluarte-verify-export on the ZIP.

Limitations
-----------
- unknown and unsupported results are not compliant and not failing: Baluarte could not
  establish the value, or GitLab does not offer the feature.
- A rule evaluation is supporting evidence for an organization-defined control objective; it
  is not a SOC 2 certification, ISO 27001 certification, or NIST authorization.
- Digests show whether a row changed after it was written. They are not anchored outside the
  database, so a database superuser could rewrite a row and its digest together.
- The export covers only what the GitLab token can see; see Population above.
- Cells that a spreadsheet would read as formulas start with an apostrophe.
"""


class ExportScope(BaseModel):
    """What to export. Every field narrows the export; ``all`` must be set to export everything."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    all: bool = Field(False, description="Export everything. Cannot be combined with filters.")
    group: str | None = Field(
        None,
        min_length=1,
        max_length=255,
        description="Group full path: projects in this group and all its subgroups.",
    )
    projects: list[PositiveInt] = Field(
        default_factory=list, max_length=500, description="Project GitLab IDs."
    )
    policy: str | None = Field(None, min_length=1, max_length=63, description="Policy name.")
    rule: str | None = Field(None, min_length=1, max_length=63, description="Rule ID.")
    outcome: Outcome | None = Field(None, description="Outcome of the exported evaluations.")
    finding_state: FindingState | None = Field(
        None,
        description="Only findings in this state, and evaluations of their project and rule.",
    )
    framework: FrameworkId | None = Field(
        None, description="With control_id: only rules of the types mapped to that control."
    )
    control_id: str | None = Field(
        None, min_length=1, max_length=20, description="A control of framework, e.g. CC8.1."
    )
    since: AwareDatetime | None = Field(None, description="Evaluated at or after (inclusive).")
    until: AwareDatetime | None = Field(None, description="Evaluated before (exclusive).")
    include_people: bool = Field(
        False,
        description="Add time logged per person (needs time:read_people; limited to your "
        "manager scope). Audited and noted in the manifest.",
    )

    @model_validator(mode="after")
    def _bounded(self) -> "ExportScope":
        narrowed = [
            name
            for name in self.model_fields_set
            if name not in ("all", "include_people") and getattr(self, name)
        ]
        if self.all and narrowed:
            raise ValueError("all cannot be combined with other scope fields")
        if not self.all and not narrowed:
            raise ValueError("choose a scope, or set all to true to export everything")
        if (self.framework is None) != (self.control_id is None):
            raise ValueError("framework and control_id go together")
        if self.since and self.until and self.since >= self.until:
            raise ValueError("since must be before until")
        if self.group is not None and self.group.strip("/") != self.group:
            raise ValueError("group is a full path without leading or trailing slashes")
        return self

    def described(self) -> dict[str, Any]:
        """The scope as stored in exports and audit events: only the fields that were set."""
        return self.model_dump(mode="json", exclude_defaults=True)


class ScopeError(ValueError):
    """The scope names something the inventory does not hold, or matches too much."""


@dataclass
class FileDigest:
    rows: int = 0
    bytes: int = 0
    sha256: str = ""


@dataclass
class ExportResult:
    """What was sent, for the completion audit event and the manifest."""

    bytes: int = 0
    sha256: str = ""
    rows: dict[str, int] = field(default_factory=dict)
    files: dict[str, FileDigest] = field(default_factory=dict)
    # JSON exports: the digest of each section's rows.
    sections: dict[str, FileDigest] = field(default_factory=dict)
    # SHA-256 of the manifest's canonical JSON, for the audit event.
    manifest_sha256: str = ""


def _ts(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _like_prefix(path: str) -> str:
    escaped = path.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}/%"


def _user(user_id: int | None) -> str | None:
    """People as the audit log names them: the internal ID, never a name or email."""
    return None if user_id is None else f"user:{user_id}"


def _safe(row: dict[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = redact_value(row)
    return redacted


class EvidenceExport:
    """One export, bound to a read-only snapshot. Call :meth:`plan`, then :meth:`stream` once."""

    FORMAT = FORMAT
    # Sections written as JSON lines in a ZIP; the others are CSV files.
    JSONL: tuple[str, ...] = ("observations", "timesheet_lines")
    PREFIX = "baluarte-evidence"

    def __init__(
        self,
        engine: Engine,
        settings: GitLabSettings,
        scope: ExportScope,
        fmt: ExportFormat,
        export_id: str,
        requested_by: str | None = None,
        people_projects: frozenset[int] | None = None,
        workspace: Mapping[str, Any] | None = None,
        timesheet_people: frozenset[int] = frozenset(),
    ) -> None:
        self.settings = settings
        # With include_people and a manager scope: the people whose timesheets may be exported
        # (those the requester approves). Every person's when people_projects is None.
        self.timesheet_people = timesheet_people
        # With include_people: the project row IDs whose time per person may be exported; None
        # for every project.
        self.people_projects = people_projects
        self.requested_by = requested_by
        self.scope = scope
        self.format = fmt
        self.export_id = export_id
        # The requesting session's workspace and connection (``baluarte.workspaces``).
        self.db = scoped_session(engine, workspace)
        try:
            # The first statement of the transaction, so every later read uses one snapshot.
            self.db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            self.generated_at: datetime = self.db.execute(select(func.now())).scalar_one()
            self.instance_id: int | None = self.db.scalars(
                select(GitLabInstance.id).where(GitLabInstance.base_url == settings.url)
            ).first()
            # Projects out of monitoring scope, as of the snapshot.
            self.coverage = coverage(self.db, self.instance_id)
            self.tags = tags.index(self.db, self.instance_id)
        except BaseException:
            self.db.close()
            raise
        self._observation_ids: set[int] = set()
        self._policy_ids: set[int] = set()
        self._exception_ids: set[int] = set()
        self._mapped_types: list[str] | None = None
        self.result = ExportResult()
        self.summary = manifest.Summary()

    def close(self) -> None:
        self.db.rollback()
        self.db.close()

    # Scope ----------------------------------------------------------------------------------

    def _project_scope(self) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            GitLabProject.instance_id == (self.instance_id or 0)
        ]
        if self.scope.group is not None:
            conditions.append(
                func.lower(GitLabProject.path_with_namespace).like(
                    _like_prefix(self.scope.group), escape="\\"
                )
            )
        if self.scope.projects:
            conditions.append(GitLabProject.gitlab_id.in_(self.scope.projects))
        return conditions

    def _monitored_scope(self) -> list[ColumnElement[bool]]:
        """Projects in scope that are also in monitoring scope."""
        return [*self._project_scope(), self.coverage.project_included()]

    def _group_scope(self) -> list[ColumnElement[bool]] | None:
        """Groups whose collection errors belong in the export; None when only projects."""
        if self.scope.projects:
            return None
        conditions: list[ColumnElement[bool]] = [
            GitLabGroup.instance_id == (self.instance_id or 0),
            ~self.coverage.group_excluded(),
        ]
        if self.scope.group is not None:
            path = func.lower(GitLabGroup.full_path)
            conditions.append(
                or_(
                    path == self.scope.group.lower(),
                    path.like(_like_prefix(self.scope.group), escape="\\"),
                )
            )
        return conditions

    def _control_types(self) -> list[str] | None:
        """The rule types mapped to the scope's control, or None when it names no control."""
        if self.scope.framework is None or self.scope.control_id is None:
            return None
        if self._mapped_types is None:
            mapping = effective_mapping(self.db)
            self._mapped_types = mapping.rule_types(self.scope.framework, self.scope.control_id)
        return self._mapped_types

    def _check_targets(self) -> None:
        scope = self.scope
        if scope.framework is not None and scope.control_id is not None:
            if control_catalogue.control(scope.framework, scope.control_id) is None:
                raise ScopeError(f"No control {scope.control_id!r} in {scope.framework}")
        if self.scope.group is not None:
            known = self.db.scalars(
                select(GitLabGroup.id).where(
                    GitLabGroup.instance_id == (self.instance_id or 0),
                    func.lower(GitLabGroup.full_path) == self.scope.group.lower(),
                )
            ).first()
            if known is None:
                raise ScopeError(f"No group with the path {self.scope.group!r} is in the inventory")
        if self.scope.projects:
            found = set(
                self.db.scalars(
                    select(GitLabProject.gitlab_id).where(
                        GitLabProject.instance_id == (self.instance_id or 0),
                        GitLabProject.gitlab_id.in_(self.scope.projects),
                    )
                )
            )
            missing = sorted(set(self.scope.projects) - found)
            if missing:
                shown = ", ".join(str(gitlab_id) for gitlab_id in missing[:10])
                more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
                raise ScopeError(f"Projects not in the inventory: {shown}{more}")

    def _evaluation_conditions(self) -> list[ColumnElement[bool]]:
        scope = self.scope
        conditions = self._monitored_scope()
        if scope.policy is not None:
            conditions.append(Evaluation.policy_name == scope.policy)
        if scope.rule is not None:
            conditions.append(Evaluation.rule_id == scope.rule)
        if scope.outcome is not None:
            conditions.append(Evaluation.outcome == scope.outcome)
        types = self._control_types()
        if types is not None:
            conditions.append(Evaluation.rule_type.in_(types))
        if scope.since is not None:
            conditions.append(Evaluation.evaluated_at >= scope.since)
        if scope.until is not None:
            conditions.append(Evaluation.evaluated_at < scope.until)
        if scope.since is None and scope.until is None:
            latest = (
                select(func.max(Evaluation.id))
                .where(Evaluation.instance_id == (self.instance_id or 0))
                .group_by(Evaluation.project_id, Evaluation.policy_name, Evaluation.rule_id)
            )
            conditions.append(Evaluation.id.in_(latest))
        if scope.finding_state is not None:
            conditions.append(
                exists().where(
                    Finding.project_id == Evaluation.project_id,
                    Finding.policy_name == Evaluation.policy_name,
                    Finding.rule_id == Evaluation.rule_id,
                    Finding.state == scope.finding_state,
                )
            )
        return conditions

    def _finding_conditions(self) -> list[ColumnElement[bool]]:
        scope = self.scope
        conditions = self._monitored_scope()
        if scope.policy is not None:
            conditions.append(Finding.policy_name == scope.policy)
        if scope.rule is not None:
            conditions.append(Finding.rule_id == scope.rule)
        if scope.outcome is not None:
            conditions.append(Finding.latest_outcome == scope.outcome)
        if scope.finding_state is not None:
            conditions.append(Finding.state == scope.finding_state)
        types = self._control_types()
        if types is not None:
            # Aliased: the findings query already joins the latest evaluation.
            typed = aliased(Evaluation)
            conditions.append(
                exists().where(
                    typed.id == Finding.latest_evaluation_id,
                    typed.rule_type.in_(types),
                )
            )
        # With a window: findings that were open at some point inside it.
        if scope.until is not None:
            conditions.append(Finding.first_seen_at < scope.until)
        if scope.since is not None:
            still_open = or_(Finding.resolved_at.is_(None), Finding.resolved_at >= scope.since)
            conditions.append(still_open)
        return conditions

    def _exception_conditions(self) -> list[ColumnElement[bool]]:
        """Exceptions in scope; with a window, those in force or pending at some point in it."""
        scope = self.scope
        conditions = self._monitored_scope()
        if scope.policy is not None:
            conditions.append(PolicyException.policy_name == scope.policy)
        if scope.rule is not None:
            conditions.append(PolicyException.rule_id == scope.rule)
        types = self._control_types()
        if types is not None:
            # A rule's type is recorded with its results, not with the exception.
            typed = aliased(Evaluation)
            conditions.append(
                exists().where(
                    typed.policy_name == PolicyException.policy_name,
                    typed.rule_id == PolicyException.rule_id,
                    typed.rule_type.in_(types),
                )
            )
        if scope.until is not None:
            conditions.append(PolicyException.requested_at < scope.until)
        if scope.since is not None:
            # When it stopped mattering: revoked or expired, rejected, or else its expiry.
            ended = func.coalesce(
                PolicyException.ended_at,
                case(
                    (PolicyException.state == "rejected", PolicyException.decided_at),
                    else_=PolicyException.expires_at,
                ),
            )
            conditions.append(ended >= scope.since)
        return conditions

    def _project_error_conditions(self) -> list[ColumnElement[bool]]:
        return [
            *self._monitored_scope(),
            or_(GitLabProject.state != "active", GitLabProject.last_error.is_not(None)),
        ]

    def _group_error_conditions(self) -> list[ColumnElement[bool]] | None:
        groups = self._group_scope()
        if groups is None:
            return None
        return [*groups, or_(GitLabGroup.state != "active", GitLabGroup.last_error.is_not(None))]

    def _count(self, model: Any, conditions: Sequence[ColumnElement[bool]] | None) -> int:
        if conditions is None:
            return 0
        return self.db.execute(
            select(func.count()).select_from(model).where(*conditions)
        ).scalar_one()

    def plan(self) -> dict[str, int]:
        """Check the scope and count the rows it selects; raises :class:`ScopeError`."""
        self._check_targets()
        evaluations = (
            select(Evaluation.id)
            .join(GitLabProject, GitLabProject.id == Evaluation.project_id)
            .where(*self._evaluation_conditions())
        )
        findings = (
            select(Finding.id)
            .join(GitLabProject, GitLabProject.id == Finding.project_id)
            .where(*self._finding_conditions())
        )
        counts = {
            "inventory": self._count(GitLabProject, self._project_scope()),
            "evaluations": self._count(evaluations.subquery(), []),
            "findings": self._count(findings.subquery(), []),
            "collection_errors": self._count(GitLabProject, self._project_error_conditions())
            + self._count(GitLabGroup, self._group_error_conditions()),
            "exceptions": self._count(
                select(PolicyException.id)
                .join(GitLabProject, GitLabProject.id == PolicyException.project_id)
                .where(*self._exception_conditions())
                .subquery(),
                [],
            ),
        }
        total = sum(counts.values())
        if total > MAX_ROWS:
            raise ScopeError(
                f"This scope selects {total} rows; an export holds at most {MAX_ROWS}. "
                "Narrow it by group, project, policy, rule or time window."
            )
        return counts

    # Rows -----------------------------------------------------------------------------------

    def _pages(self, statement: Any, key: Any) -> Iterator[Any]:
        last: Any = None
        while True:
            page = statement if last is None else statement.where(key > last)
            rows = self.db.execute(page.order_by(key).limit(PAGE)).all()
            yield from rows
            if len(rows) < PAGE:
                return
            last = rows[-1][-1]

    def inventory(self) -> Iterator[dict[str, Any]]:
        statement = select(GitLabProject, GitLabProject.id).where(*self._project_scope())
        for project, _ in self._pages(statement, GitLabProject.id):
            covering = self.coverage.of(project)
            yield _safe(
                {
                    "gitlab_id": project.gitlab_id,
                    "path_with_namespace": project.path_with_namespace,
                    "name": project.name,
                    "namespace_gitlab_id": project.namespace_gitlab_id,
                    "namespace_kind": project.namespace_kind,
                    "visibility": project.visibility,
                    "archived": project.archived,
                    "default_branch": project.default_branch,
                    "state": project.state,
                    "first_seen_at": _ts(project.first_seen_at),
                    "last_seen_at": _ts(project.last_seen_at),
                    "last_error": project.last_error,
                    "last_error_at": _ts(project.last_error_at),
                    "monitoring_excluded": covering is not None,
                    "exclusion_id": covering.exclusion_id if covering else None,
                    "excluded_via": covering.via if covering else None,
                    "tags": ";".join(
                        f"{a.key}={a.value}" for a in self.tags.of_project(project.id)
                    ),
                }
            )

    def _time_conditions(self) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [
            TimeEntry.instance_id == (self.instance_id or 0),
            TimeEntry.project_id.in_(select(GitLabProject.id).where(*self._monitored_scope())),
        ]
        if self.people_projects is not None:
            conditions.append(TimeEntry.project_id.in_(sorted(self.people_projects)))
        if self.scope.since is not None:
            conditions.append(TimeEntry.spent_at >= self.scope.since)
        if self.scope.until is not None:
            conditions.append(TimeEntry.spent_at < self.scope.until)
        return conditions

    def time_entries(self) -> Iterator[dict[str, Any]]:
        # The key column comes last: _pages continues from it.
        statement = (
            select(TimeEntry, GitLabProject, TimeEntry.id)
            .join(GitLabProject, GitLabProject.id == TimeEntry.project_id)
            .where(*self._time_conditions())
        )
        for entry, project, _ in self._pages(statement, TimeEntry.id):
            yield _safe(
                {
                    "timelog_id": entry.timelog_id,
                    "project_gitlab_id": project.gitlab_id,
                    "project_path": project.path_with_namespace,
                    "username": entry.username,
                    "spent_at": _ts(entry.spent_at),
                    "seconds": entry.seconds,
                    "issue_iid": entry.issue_iid,
                    "merge_request_iid": entry.merge_request_iid,
                    "labels": ";".join(entry.labels or []),
                    "milestone": entry.milestone,
                    "summary_sha256": entry.summary_sha256,
                    "observation_id": entry.observation_id,
                    "removed_at": _ts(entry.removed_at),
                }
            )

    def _timesheet_conditions(self) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = [Timesheet.state != "open"]
        if self.people_projects is not None:
            conditions.append(Timesheet.person_id.in_(sorted(self.timesheet_people)))
        if self.scope.since is not None:
            conditions.append(Timesheet.period_end >= self.scope.since.astimezone(UTC).date())
        if self.scope.until is not None:
            conditions.append(Timesheet.period_start <= self.scope.until.astimezone(UTC).date())
        return conditions

    def timesheets(self) -> Iterator[dict[str, Any]]:
        statement = select(Timesheet, Timesheet.id).where(*self._timesheet_conditions())
        for sheet, _ in self._pages(statement, Timesheet.id):
            yield _safe(
                {
                    "id": sheet.id,
                    "person_id": sheet.person_id,
                    "period_start": sheet.period_start.isoformat(),
                    "period_end": sheet.period_end.isoformat(),
                    "version": sheet.version,
                    "state": sheet.state,
                    "corrects_id": sheet.corrects_id,
                    "correction_reason": sheet.correction_reason,
                    "round_minutes": sheet.round_minutes,
                    "minutes": sheet.minutes,
                    "digest": sheet.digest,
                    "submitted_at": _ts(sheet.submitted_at),
                    "decided_at": _ts(sheet.decided_at),
                    "decided_by": _user(sheet.decided_by_user_id),
                    "decided_as": sheet.decided_as,
                    "decision_reason": sheet.decision_reason,
                    "superseded_at": _ts(sheet.superseded_at),
                }
            )

    def timesheet_lines(self) -> Iterator[dict[str, Any]]:
        statement = (
            select(TimesheetLine, TimesheetLine.id)
            .join(Timesheet, Timesheet.id == TimesheetLine.timesheet_id)
            .where(*self._timesheet_conditions())
        )
        for line, _ in self._pages(statement, TimesheetLine.id):
            # Every field the line's digest covers, as baluarte.timecapture.timesheets hashes it.
            yield _safe(
                {
                    "id": line.id,
                    "timesheet_id": line.timesheet_id,
                    "kind": line.kind,
                    "source_id": line.record_id if line.kind == "native" else line.time_entry_id,
                    "work_date": line.work_date.isoformat(),
                    "minutes": line.minutes,
                    "rounded_minutes": line.rounded_minutes,
                    "category": line.category,
                    "leave_type": line.leave_type,
                    "target_kind": line.target_kind,
                    "reference": line.reference,
                    "description": line.description,
                    "timelog_id": line.timelog_id,
                    "summary_sha256": line.summary_sha256,
                    "digest": line.digest,
                }
            )

    def evaluations(self) -> Iterator[dict[str, Any]]:
        statement = (
            select(
                Evaluation,
                Policy.version,
                GitLabProject.gitlab_id,
                GitLabProject.path_with_namespace,
                Evaluation.id,
            )
            .join(Policy, Policy.id == Evaluation.policy_id)
            .join(GitLabProject, GitLabProject.id == Evaluation.project_id)
            .where(*self._evaluation_conditions())
        )
        for evaluation, version, gitlab_id, path, _ in self._pages(statement, Evaluation.id):
            if evaluation.observation_id is not None:
                self._observation_ids.add(evaluation.observation_id)
            self._observation_ids.update(evaluation.observation_ids or ())
            self._policy_ids.add(evaluation.policy_id)
            if evaluation.exception_id is not None:
                self._exception_ids.add(evaluation.exception_id)
            yield _safe(
                {
                    "id": evaluation.id,
                    "evaluated_at": _ts(evaluation.evaluated_at),
                    "evaluation_run_id": evaluation.evaluation_run_id,
                    "project_gitlab_id": gitlab_id,
                    "project_path": path,
                    "policy_name": evaluation.policy_name,
                    "policy_version": version,
                    "policy_id": evaluation.policy_id,
                    "rule_id": evaluation.rule_id,
                    "rule_type": evaluation.rule_type,
                    "severity": evaluation.severity,
                    "outcome": evaluation.outcome,
                    "reason": evaluation.reason,
                    "unknown_reasons": list(evaluation.unknown_reasons),
                    "expected": evaluation.expected,
                    "observed": evaluation.observed,
                    "source": evaluation.source,
                    "observed_at": _ts(evaluation.observed_at),
                    "observation_id": evaluation.observation_id,
                    "capability_name": evaluation.capability_name,
                    "capability_status": evaluation.capability_status,
                    "collection_kind": evaluation.collection_kind,
                    "collection_status": evaluation.collection_status,
                    "collection_last_success_at": _ts(evaluation.collection_last_success_at),
                    "ancestry": evaluation.ancestry,
                    "exception_id": evaluation.exception_id,
                    "observation_ids": evaluation.observation_ids,
                    "evidence_digest": evaluation.evidence_digest,
                }
            )

    def findings(self) -> Iterator[dict[str, Any]]:
        statement = (
            select(
                Finding,
                GitLabProject.gitlab_id,
                GitLabProject.path_with_namespace,
                Evaluation.observation_id,
                Finding.id,
            )
            .join(GitLabProject, GitLabProject.id == Finding.project_id)
            .join(Evaluation, Evaluation.id == Finding.latest_evaluation_id)
            .where(*self._finding_conditions())
        )
        for finding, gitlab_id, path, observation_id, _ in self._pages(statement, Finding.id):
            if observation_id is not None:
                self._observation_ids.add(observation_id)
            self._policy_ids.add(finding.policy_id)
            if finding.exception_id is not None:
                self._exception_ids.add(finding.exception_id)
            yield _safe(
                {
                    "id": finding.id,
                    "project_gitlab_id": gitlab_id,
                    "project_path": path,
                    "policy_name": finding.policy_name,
                    "policy_id": finding.policy_id,
                    "rule_id": finding.rule_id,
                    "severity": finding.severity,
                    "state": finding.state,
                    "resolution": finding.resolution,
                    "latest_outcome": finding.latest_outcome,
                    "latest_evaluation_id": finding.latest_evaluation_id,
                    "latest_observation_id": observation_id,
                    "first_seen_at": _ts(finding.first_seen_at),
                    "last_seen_at": _ts(finding.last_seen_at),
                    "resolved_at": _ts(finding.resolved_at),
                    "exception_id": finding.exception_id,
                }
            )

    def observations(self) -> Iterator[dict[str, Any]]:
        ids = sorted(self._observation_ids)
        for start in range(0, len(ids), PAGE):
            rows = self.db.execute(
                select(Observation, GitLabProject.gitlab_id, GitLabProject.path_with_namespace)
                .outerjoin(GitLabProject, GitLabProject.id == Observation.project_id)
                .where(Observation.id.in_(ids[start : start + PAGE]))
                .order_by(Observation.id)
            ).all()
            for observation, gitlab_id, path in rows:
                payload = observation.payload
                withheld = payload is not None and redact_value(payload) != payload
                row = _safe(
                    {
                        "id": observation.id,
                        "project_gitlab_id": gitlab_id,
                        "project_path": path,
                        "source": observation.source,
                        "source_ref": observation.source_ref,
                        "collected_at": _ts(observation.collected_at),
                        "collection_status": observation.collection_status,
                        "collection_run_id": observation.collection_run_id,
                        "collection_job_id": observation.collection_job_id,
                        "payload_digest": observation.payload_digest,
                        "digest_valid": verify(observation),
                        "payload_withheld": withheld,
                        "error": observation.error,
                    }
                )
                # The payload is exported exactly as stored, so its digest can be checked.
                row["payload"] = None if withheld else payload
                yield row

    def policies(self) -> Iterator[dict[str, Any]]:
        ids = sorted(self._policy_ids)
        for start in range(0, len(ids), PAGE):
            for policy in self.db.scalars(
                select(Policy).where(Policy.id.in_(ids[start : start + PAGE])).order_by(Policy.id)
            ):
                source = redact_value(policy.source_yaml)
                yield {
                    "id": policy.id,
                    "name": policy.name,
                    "version": policy.version,
                    "yaml_digest": policy.yaml_digest,
                    "effective_at": _ts(policy.effective_at),
                    "created_at": _ts(policy.created_at),
                    "source_yaml_redacted": source != policy.source_yaml,
                    "source_yaml": source,
                }

    def exceptions(self) -> Iterator[dict[str, Any]]:
        in_scope = (
            select(PolicyException.id)
            .join(GitLabProject, GitLabProject.id == PolicyException.project_id)
            .where(*self._exception_conditions())
        )
        ids = sorted(set(self.db.scalars(in_scope)) | self._exception_ids)
        for start in range(0, len(ids), PAGE):
            rows = self.db.execute(
                select(
                    PolicyException,
                    effective_state(),
                    GitLabProject.gitlab_id,
                    GitLabProject.path_with_namespace,
                )
                .join(GitLabProject, GitLabProject.id == PolicyException.project_id)
                .where(PolicyException.id.in_(ids[start : start + PAGE]))
                .order_by(PolicyException.id)
            ).all()
            for row, effective, gitlab_id, path in rows:
                yield _safe(
                    {
                        "id": row.id,
                        "project_gitlab_id": gitlab_id,
                        "project_path": path,
                        "policy_name": row.policy_name,
                        "rule_id": row.rule_id,
                        "state": row.state,
                        # The database clock of this export's snapshot, as the API reads it.
                        "effective_state": effective,
                        "justification": row.justification,
                        "requested_by": _user(row.requested_by_user_id),
                        "requested_at": _ts(row.requested_at),
                        "expires_at": _ts(row.expires_at),
                        "decided_by": _user(row.decided_by_user_id),
                        "decided_at": _ts(row.decided_at),
                        "decision_note": row.decision_note,
                        "ended_by": _user(row.ended_by_user_id),
                        "ended_at": _ts(row.ended_at),
                        "end_note": row.end_note,
                    }
                )

    def collection_errors(self) -> Iterator[dict[str, Any]]:
        projects = select(GitLabProject, GitLabProject.id).where(*self._project_error_conditions())
        for project, _ in self._pages(projects, GitLabProject.id):
            yield _safe(
                {
                    "resource_type": "project",
                    "gitlab_id": project.gitlab_id,
                    "path": project.path_with_namespace,
                    "state": project.state,
                    "error": project.last_error,
                    "error_at": _ts(project.last_error_at),
                    "last_seen_at": _ts(project.last_seen_at),
                }
            )
        conditions = self._group_error_conditions()
        if conditions is None:
            return
        groups = select(GitLabGroup, GitLabGroup.id).where(*conditions)
        for group, _ in self._pages(groups, GitLabGroup.id):
            yield _safe(
                {
                    "resource_type": "group",
                    "gitlab_id": group.gitlab_id,
                    "path": group.full_path,
                    "state": group.state,
                    "error": group.last_error,
                    "error_at": _ts(group.last_error_at),
                    "last_seen_at": _ts(group.last_seen_at),
                }
            )

    def _runs(self, model: Any, kind: Any) -> list[Any]:
        instance = model.instance_id == (self.instance_id or 0)
        if self.scope.since is not None or self.scope.until is not None:
            window: list[ColumnElement[bool]] = [instance]
            if self.scope.since is not None:
                window.append(model.started_at >= self.scope.since)
            if self.scope.until is not None:
                window.append(model.started_at < self.scope.until)
            return list(self.db.scalars(select(model).where(*window).order_by(model.id)))
        finished = and_(instance, model.status != "running")
        if kind is None:
            latest = select(func.max(model.id)).where(finished)
        else:
            latest = select(func.max(model.id)).where(finished).group_by(kind)
        return list(self.db.scalars(select(model).where(model.id.in_(latest)).order_by(model.id)))

    def collection_runs(self) -> Iterator[dict[str, Any]]:
        for run in self._runs(CollectionRun, CollectionRun.kind):
            yield _safe(self._run_row("collection", run.kind, run))
        for run in self._runs(EvaluationRun, None):
            yield _safe(self._run_row("evaluation", "evaluation", run))

    @staticmethod
    def _run_row(run_type: str, kind: str, run: Any) -> dict[str, Any]:
        return {
            "run_type": run_type,
            "id": run.id,
            "kind": kind,
            "status": run.status,
            "started_at": _ts(run.started_at),
            "finished_at": _ts(run.finished_at),
            "error": run.error,
            "counts": run.counts,
        }

    def metadata(self) -> dict[str, Any]:
        collection = collection_freshness.report(self.db, self.instance_id, self.settings)
        evaluation = evaluation_freshness.report(self.db, self.instance_id, self.settings)
        return _safe(
            {
                "format": self.FORMAT,
                "export_id": self.export_id,
                "generated_at": _ts(self.generated_at),
                "instance": self.settings.url,
                "scope": self.scope.described(),
                "freshness": {
                    "collection": collection.model_dump(mode="json"),
                    "evaluation": evaluation.model_dump(mode="json"),
                },
            }
        )

    def _rows(self, name: str, rows: Callable[[], Iterator[dict[str, Any]]]) -> Iterator[Any]:
        for row in rows():
            self.summary.add(name, row)
            yield row

    def _monitoring_scope(self) -> dict[str, Any]:
        """Active exclusions and how many inventory projects in the export's scope they cover."""
        rows = self.db.scalars(
            select(ScopeExclusion)
            .where(
                ScopeExclusion.instance_id == (self.instance_id or 0),
                ScopeExclusion.state == "active",
            )
            .order_by(ScopeExclusion.id)
        ).all()
        excluded = self._count(
            GitLabProject, [*self._project_scope(), self.coverage.project_excluded()]
        )
        return {
            "exclusions": [
                {
                    "id": row.id,
                    "target_type": row.target_type,
                    "target_id": row.target_id,
                    "target_path": row.target_path,
                    "since": _ts(row.decided_at),
                    "justification_sha256": justification_sha256(row.justification),
                }
                for row in rows
            ],
            "excluded_projects": excluded,
        }

    def _manifest(
        self,
        meta: dict[str, Any],
        contents: list[dict[str, Any]],
        metadata_sha256: str | None = None,
    ) -> dict[str, Any]:
        built = manifest.build(
            meta=meta,
            package="json" if self.format == "json" else "zip",
            baluarte_version=__version__,
            requested_by=self.requested_by,
            counts=self.result.rows,
            contents=contents,
            summary=self.summary,
            metadata_sha256=metadata_sha256,
            governance={"require_review": policy_changes.review_required(self.db)},
            operations=operations_summary(self.db),
            control_mapping=self._control_mapping(),
            monitoring_scope=self._monitoring_scope(),
            evidence_package=self._package(),
            time_people=self._time_people(),
        )
        self.result.manifest_sha256 = details_digest(built)
        return built

    def _control_mapping(self) -> dict[str, Any]:
        return mapping_summary(self.db)

    def _time_people(self) -> dict[str, Any] | None:
        """Whether time per person is included, and for which projects; None when it is not."""
        if not self.scope.include_people:
            return None
        return {
            "included": True,
            "projects": "all" if self.people_projects is None else "manager_scope",
            "entries": self.result.rows.get("time_entries", 0),
            "timesheet_people": "all" if self.people_projects is None else "approved_by_requester",
            "timesheets": self.result.rows.get("timesheets", 0),
            "timesheet_lines": self.result.rows.get("timesheet_lines", 0),
        }

    def _package(self) -> dict[str, Any] | None:
        """The audit-period package's period and sample; None for a scoped export."""
        return None

    def columns(self, name: str) -> tuple[str, ...]:
        return COLUMNS[name]

    def attachments(self) -> list[tuple[str, Callable[[], bytes]]]:
        """Files written into a ZIP after the sections, each built from the same snapshot."""
        return []

    def readme(self, meta: dict[str, Any]) -> str:
        return README.format(
            export_id=self.export_id,
            generated_at=meta["generated_at"],
            instance=meta["instance"],
            format=self.FORMAT,
            scope=_dumps(meta["scope"]),
            population=textwrap.fill(manifest.population(meta)["statement"], width=92),
        )

    def sections(self) -> list[tuple[str, Callable[[], Iterator[dict[str, Any]]]]]:
        return [
            ("inventory", self.inventory),
            ("evaluations", self.evaluations),
            ("findings", self.findings),
            ("observations", self.observations),
            ("policies", self.policies),
            ("exceptions", self.exceptions),
            ("collection_errors", self.collection_errors),
            ("collection_runs", self.collection_runs),
            *(
                [
                    ("time_entries", self.time_entries),
                    ("timesheets", self.timesheets),
                    ("timesheet_lines", self.timesheet_lines),
                ]
                if self.scope.include_people
                else []
            ),
        ]

    # Output ---------------------------------------------------------------------------------

    def filename(self) -> str:
        stamp = self.generated_at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        extension = "json" if self.format == "json" else "zip"
        return f"{self.PREFIX}-{stamp}-{self.export_id[:8]}.{extension}"

    def stream(self, on_complete: Callable[[ExportResult], None]) -> Iterator[bytes]:
        """The export's bytes. ``on_complete`` runs only when every byte has been produced."""
        digest = hashlib.sha256()
        try:
            chunks = self._json() if self.format == "json" else self._zip()
            for chunk in chunks:
                if chunk:
                    digest.update(chunk)
                    self.result.bytes += len(chunk)
                    yield chunk
            self.result.sha256 = digest.hexdigest()
            on_complete(self.result)
        finally:
            self.close()

    def _json(self) -> Iterator[bytes]:
        meta = self.metadata()
        head = _dumps(meta)[:-1]  # leave the object open for the sections
        yield head.encode()
        for name, rows in self.sections():
            yield f',\n"{name}":['.encode()
            record = FileDigest()
            digest = hashlib.sha256()
            for row in self._rows(name, rows):
                yield (("," if record.rows else "") + "\n" + _dumps(row)).encode()
                line = (_canonical(row) + "\n").encode()
                digest.update(line)
                record.bytes += len(line)
                record.rows += 1
            yield b"\n]"
            record.sha256 = digest.hexdigest()
            self.result.sections[name] = record
            self.result.rows[name] = record.rows
        contents = [
            {"name": name, "rows": record.rows, "sha256": record.sha256}
            for name, record in self.result.sections.items()
        ]
        built = self._manifest(meta, contents, metadata_sha256=details_digest(meta))
        yield (',\n"counts":' + _dumps(self.result.rows)).encode()
        yield (',\n"manifest":' + _dumps(built) + "}\n").encode()

    def _zip(self) -> Iterator[bytes]:
        sink = _Sink()
        archive = zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED)
        meta = self.metadata()
        readme = self.readme(meta)
        yield from self._zip_file(archive, sink, "README.txt", iter([readme]), rows=False)
        meta_text = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
        yield from self._zip_file(archive, sink, "export.json", iter([meta_text]), rows=False)
        for name, rows in self.sections():
            if name in self.JSONL:
                lines = (_dumps(row) + "\n" for row in self._rows(name, rows))
                yield from self._zip_file(archive, sink, f"{name}.jsonl", lines)
                self.result.rows[name] = self.result.files[f"{name}.jsonl"].rows
            else:
                filename = f"{name}.csv"
                section = self._rows(name, rows)
                yield from self._zip_file(
                    archive, sink, filename, _csv(self.columns(name), section)
                )
                self.result.rows[name] = self.result.files[filename].rows
        for name, build in self.attachments():
            yield from self._zip_file(archive, sink, name, iter([build()]), rows=False)
        contents = [
            {"name": name, "rows": record.rows, "bytes": record.bytes, "sha256": record.sha256}
            for name, record in self.result.files.items()
        ]
        built = self._manifest(meta, contents)
        manifest_text = json.dumps(built, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        yield from self._zip_file(archive, sink, "manifest.json", iter([manifest_text]), rows=False)
        sums = "".join(f"{f.sha256}  {name}\n" for name, f in self.result.files.items())
        yield from self._zip_file(archive, sink, "SHA256SUMS", iter([sums]), rows=False)
        archive.close()
        yield sink.drain()

    def _zip_file(
        self,
        archive: zipfile.ZipFile,
        sink: "_Sink",
        name: str,
        parts: Iterable[str | bytes],
        *,
        rows: bool = True,
    ) -> Iterator[bytes]:
        info = zipfile.ZipInfo(name, date_time=_ZIP_TIME)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        digest = hashlib.sha256()
        record = FileDigest()
        with archive.open(info, "w") as handle:
            for index, part in enumerate(parts):
                data = part if isinstance(part, bytes) else part.encode()
                digest.update(data)
                record.bytes += len(data)
                if rows and not (name.endswith(".csv") and index == 0):
                    record.rows += 1
                handle.write(data)
                yield sink.drain()
        record.sha256 = digest.hexdigest()
        self.result.files[name] = record
        yield sink.drain()


COLUMNS: dict[str, tuple[str, ...]] = {
    "inventory": (
        "gitlab_id",
        "path_with_namespace",
        "name",
        "namespace_gitlab_id",
        "namespace_kind",
        "visibility",
        "archived",
        "default_branch",
        "state",
        "first_seen_at",
        "last_seen_at",
        "last_error",
        "last_error_at",
        "monitoring_excluded",
        "exclusion_id",
        "excluded_via",
        "tags",
    ),
    "time_entries": (
        "timelog_id",
        "project_gitlab_id",
        "project_path",
        "username",
        "spent_at",
        "seconds",
        "issue_iid",
        "merge_request_iid",
        "labels",
        "milestone",
        "summary_sha256",
        "observation_id",
        "removed_at",
    ),
    "timesheets": (
        "id",
        "person_id",
        "period_start",
        "period_end",
        "version",
        "state",
        "corrects_id",
        "correction_reason",
        "round_minutes",
        "minutes",
        "digest",
        "submitted_at",
        "decided_at",
        "decided_by",
        "decided_as",
        "decision_reason",
        "superseded_at",
    ),
    "timesheet_lines": (
        "id",
        "timesheet_id",
        "kind",
        "source_id",
        "work_date",
        "minutes",
        "rounded_minutes",
        "category",
        "leave_type",
        "target_kind",
        "reference",
        "description",
        "timelog_id",
        "summary_sha256",
        "digest",
    ),
    "evaluations": (
        "id",
        "evaluated_at",
        "evaluation_run_id",
        "project_gitlab_id",
        "project_path",
        "policy_name",
        "policy_version",
        "policy_id",
        "rule_id",
        "rule_type",
        "severity",
        "outcome",
        "reason",
        "unknown_reasons",
        "expected",
        "observed",
        "source",
        "observed_at",
        "observation_id",
        "capability_name",
        "capability_status",
        "collection_kind",
        "collection_status",
        "collection_last_success_at",
        "ancestry",
        "exception_id",
        "observation_ids",
        "evidence_digest",
    ),
    "findings": (
        "id",
        "project_gitlab_id",
        "project_path",
        "policy_name",
        "policy_id",
        "rule_id",
        "severity",
        "state",
        "resolution",
        "latest_outcome",
        "latest_evaluation_id",
        "latest_observation_id",
        "first_seen_at",
        "last_seen_at",
        "resolved_at",
        "exception_id",
    ),
    "policies": (
        "id",
        "name",
        "version",
        "yaml_digest",
        "effective_at",
        "created_at",
        "source_yaml_redacted",
        "source_yaml",
    ),
    "exceptions": (
        "id",
        "project_gitlab_id",
        "project_path",
        "policy_name",
        "rule_id",
        "state",
        "effective_state",
        "justification",
        "requested_by",
        "requested_at",
        "expires_at",
        "decided_by",
        "decided_at",
        "decision_note",
        "ended_by",
        "ended_at",
        "end_note",
    ),
    "collection_errors": (
        "resource_type",
        "gitlab_id",
        "path",
        "state",
        "error",
        "error_at",
        "last_seen_at",
    ),
    "collection_runs": (
        "run_type",
        "id",
        "kind",
        "status",
        "started_at",
        "finished_at",
        "error",
        "counts",
    ),
}


class _Sink:
    """A write-only file for :class:`zipfile.ZipFile` that hands its bytes out as they come."""

    def __init__(self) -> None:
        self._chunks: list[bytes] = []

    def write(self, data: bytes) -> int:
        self._chunks.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None

    def drain(self) -> bytes:
        data = b"".join(self._chunks)
        self._chunks.clear()
        return data


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _canonical(value: Any) -> str:
    """The canonical JSON the manifest's section digests are computed over."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def cell(value: Any) -> str:
    """One CSV cell. Text a spreadsheet would run as a formula gets a leading apostrophe."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    rendered = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    )
    if rendered.startswith(_FORMULA_START):
        return "'" + rendered
    return rendered


def _csv(columns: Sequence[str], rows: Iterable[dict[str, Any]]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")

    def line(values: Iterable[str]) -> str:
        writer.writerow(values)
        text = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
        return text

    yield line(columns)
    for row in rows:
        yield line(cell(row[column]) for column in columns)
