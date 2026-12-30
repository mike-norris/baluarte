"""The audit-period evidence package: one ZIP for a period an auditor examines (FR-018).

Built on the scoped export (:mod:`baluarte.evidence.export`) in the same read-only snapshot, with
the same manifest and ``SHA256SUMS``. Results are as of the period's end (``to``): the latest
evaluation run finished by then (none is 409 ``no_evaluation_run``), findings as they stood
(:mod:`baluarte.evidence.as_of`), and the mapping and scope in force then. The change sample is
drawn with the package's seed (:mod:`baluarte.evidence.sampling`) so the same request gives the
same sample. Restricted evidence items are included only for those who may read them; people
appear as ``user:<id>``.
"""

import textwrap
from collections.abc import Callable, Iterator, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import ColumnElement, Engine, func, or_, select
from sqlalchemy.orm import aliased

from baluarte.changes import post_merge
from baluarte.changes.records import history
from baluarte.compliance.catalogue import FrameworkId
from baluarte.controls import own
from baluarte.controls.posture import effective as effective_mapping
from baluarte.controls.posture import mapping_summary
from baluarte.db.models import (
    CapturedFile,
    ChangeCursor,
    ChangeRecord,
    CompensatingControl,
    Evaluation,
    Finding,
    GitLabGroup,
    GitLabProject,
    Observation,
    OwnControl,
    PostMergeReview,
    ScopeExclusion,
    TemplateChangeSet,
)
from baluarte.evidence import bundle, gaps, manifest, sampling
from baluarte.evidence.as_of import findings_at, run_at
from baluarte.evidence.export import (
    COLUMNS,
    PAGE,
    EvidenceExport,
    ExportScope,
    ScopeError,
    _dumps,
    _like_prefix,
    _safe,
    _ts,
)
from baluarte.evidence.items import EvidenceRefused
from baluarte.evidence.observations import verify
from baluarte.integrations.gitlab.settings import GitLabSettings
from baluarte.logs import redact_value
from baluarte.scope.exclusions import coverage, justification_sha256
from baluarte.templates import records

# v3: adds framework versions, assessments, their citations, evidence items and their files,
# and evidence gaps.
FORMAT = "baluarte.evidence-package/v4"
MAX_SAMPLE = 500
MAX_GROUPS = 50
# Projects whose change history starts after the period does, listed by path; beyond, a count.
MAX_LISTED = 100

PACKAGE_COLUMNS: dict[str, tuple[str, ...]] = {
    "framework_versions": bundle.FRAMEWORK_VERSION_COLUMNS,
    "assessments": bundle.ASSESSMENT_COLUMNS,
    "control_reviews": bundle.REVIEW_COLUMNS,
    "assessment_evidence": bundle.CITATION_COLUMNS,
    "evidence_items": bundle.ITEM_COLUMNS,
    "evidence_gaps": bundle.GAP_COLUMNS,
    "changes": (
        "id",
        "kind",
        "project_gitlab_id",
        "project_path",
        "iid",
        "deployment_id",
        "sha",
        "title",
        "changed_at",
        "outcome",
        "reasons",
        "complete",
        "observation_id",
        "payload_digest",
        "sampled",
    ),
    "change_sets": (
        "id",
        "title",
        "state",
        "rationale",
        "source_kind",
        "template_versions",
        "selection",
        "sensitive",
        "targets",
        "changes",
        "skipped",
        "requested_by",
        "created_at",
        "first_approved_by",
        "first_approved_at",
        "decided_by",
        "decided_at",
        "decision_note",
        "development_decision",
        "runs",
        "cancelled_by",
        "cancelled_at",
        "finished_at",
        "controls",
        "digest",
    ),
    "change_set_items": (
        "change_set_id",
        "project_gitlab_id",
        "project_path",
        "setting",
        "kind",
        "before",
        "after",
        "reason",
        "status",
        "attempts",
        "message",
        "finished_at",
        "rollback_status",
        "rolled_back_at",
    ),
    "post_merge_reviews": (
        "id",
        "change_id",
        "kind",
        "project_gitlab_id",
        "project_path",
        "iid",
        "sha",
        "author",
        "merged_by",
        "changed_at",
        "reviewer",
        "reviewer_user_id",
        "reviewer_usernames",
        "reviewed_at",
        "days_after_merge",
        "note",
        "digest",
        "digest_valid",
    ),
    "compensating_controls": (
        "id",
        "policy_name",
        "rule_id",
        "own_control_key",
        "own_control_name",
        "justification",
        "created_by",
        "created_at",
        "ended_by",
        "ended_at",
        "covered",
        "not_covered_because",
        "compensated_results",
    ),
    "change_sample": (
        "position",
        "change_id",
        "kind",
        "project_path",
        "iid",
        "sha",
        "outcome",
    ),
}

LIMITATIONS = [
    "Evaluations, findings, the control mapping and monitoring scope are as of the period's end; "
    "changes are those that landed in the period, with the evidence recorded for them by the time "
    "the package was made (a deployment recorded after the period still shows).",
    "A change rule judges only the change history Baluarte collected: a project whose history "
    "starts after the period does has no evidence for the earlier part; evidence_package lists "
    "those projects.",
    "The sample is reproducible, not random in a security sense: anyone with the seed and the "
    "change IDs in changes.csv draws the same sample.",
]

README = """Baluarte evidence package
=========================

Export ID:     {export_id}
Generated at:  {generated_at} (database clock, UTC)
GitLab:        {instance}
Format:        {format}
Period:        {period_from} to {period_to} (from inclusive, to exclusive)
Results as of: {period_to}, from evaluation run {run_id} (finished {run_finished})
Scope:         {scope}
Sample:        {sample_size} of {population} changes, seed {seed}

Population
----------
{population_statement}

Files
-----
export.json            Package metadata: period, sample, scope and freshness at export time.
inventory.csv          Projects in scope, as the inventory holds them now. monitoring_excluded
                       marks projects out of monitoring scope at the period's end.
evaluations.csv        The results of the evaluation run in force at the period's end. A
                       change rule's result lists every observation it rests on
                       (observation_ids) and their combined evidence_digest.
findings.csv           Findings in the state they were in at the period's end.
changes.csv            Every change that landed in the period: merged merge requests, direct
                       pushes and production deployments, with their outcome under the
                       default checks (pass, fail or unknown) and sampled true when drawn.
change_sample.csv      The sampled merge requests and direct pushes, in ID order.
post_merge_reviews.csv Every review recorded in Baluarte for a change of the period after it
                       merged without the review its baseline requires, its own sample apart
                       from changes reviewed before merge: the reviewer, the provider usernames
                       checked against the change's author and merger, the days from merge to
                       review, the note, and whether the review still matches its digest.
change_evidence.jsonl  Every observation recorded for each sampled change, oldest first: what
                       GitLab returned about its approvals, pipeline, tests and deployments.
observations.jsonl     The evidence the exported evaluations and findings reference.
policies.csv           The exact policy versions referenced, with their YAML and its digest.
exceptions.csv         Policy exceptions in force or pending at some point in the period.
collection_errors.csv  Projects and groups in scope that are missing, inaccessible or failed.
collection_runs.csv    Collection and evaluation runs started in the period.
change_sets.csv        Template change sets active in the period that touch a project in
                       scope: who requested, approved and ran each (never an approver outside
                       development mode), why, the template versions and scope, and the
                       controls their settings support.
change_set_items.csv   Each change of those sets (kind change) with its before and after
                       values and its result, and each setting skipped (kind skipped) with why,
                       such as an approved template exception.
framework_versions.csv Every framework edition, so each control names the one it refers to.
assessments.csv        Approved control assessments whose period overlaps the package's: the
                       conclusion and narrative, assessor and reviewer (never the same person
                       outside development mode), and what supersedes each.
control_reviews.csv    When there are any: reviews of the organization's own controls whose
                       period overlaps the package's, by the control's accountable person
                       (works or does not, note, evidence item IDs, late or not).
compensating_controls.csv When there are any: own controls linked to a baseline rule as its
                       compensating control at some point in the period, whether each covered
                       the rule at the period's end (met, not retired, no overdue review) and
                       why not, and how many of the run's unsupported results it compensated.
assessment_evidence.csv Every citation of those assessments with the digest fixed when cited;
                       included false, with a reason, when its target is not in the package.
evidence_items.csv     Accepted evidence items for the period and every item an assessment
                       cites, with their freshness at the period's end. Restricted items the
                       requester may not read are left out and listed in the manifest.
evidence/files/        Each included item's file, named by the SHA-256 of its bytes.
evidence_gaps.csv      For a package naming a framework: each control of its current version
                       with its evidence gaps for the period (missing, stale, inaccessible,
                       incomplete). Then the organization's own controls (framework "own"):
                       those mapped to the package's framework, or every one when it names
                       none, with the framework controls each maps to.
{report}manifest.json          Every file with its SHA-256 and row count, and evidence_package: the
                       period, evaluation run, seed, sampling algorithm and sampled IDs.
SHA256SUMS             SHA-256 of every file, including manifest.json.

Verifying
---------
1. Run baluarte-verify-export on the ZIP with --manifest-sha256 set to the value in the
   evidence.package_completed audit event. It checks every file, every observation digest in
   observations.jsonl and change_evidence.jsonl, and redraws the sample from the seed. It also
   checks each evidence file against its name, each citation against what it cites, and that no
   assessment was reviewed by its assessor outside development mode.
2. Without the tool: sha256sum -c SHA256SUMS in the extracted directory; recompute each
   payload_digest as the SHA-256 of the payload's canonical JSON (keys sorted, no whitespace,
   UTF-8); and redraw the sample in Python with
   sorted(random.Random(seed).sample(sorted(ids), size)), where ids are the changes.csv IDs of
   kind merge_request or direct_push.

Limitations
-----------
- unknown results are neither compliant nor failing: GitLab did not answer, or the token or
  edition cannot read it. A change with an unread part is unknown, never a pass.
- A rule evaluation is supporting evidence for an organization-defined control objective; it is
  not a SOC 2 certification, ISO 27001 certification, or NIST authorization.
- Digests show whether a row changed after it was written. They are not anchored outside the
  database, so a database superuser could rewrite a row and its digest together.
- Results come from the period's end; changes include evidence recorded later for them.
- The package covers only what the GitLab token can see; see Population above.
"""


REPORT_LINE = (
    "report.pdf             The auditor report: each control's status for the framework, as\n"
    "                       of the period's end, with what supports it. A readable summary of\n"
    "                       this package, not a replacement for it.\n"
)


class SampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    size: int = Field(ge=1, le=MAX_SAMPLE, description="How many changes to sample.")
    seed: int | None = Field(
        None,
        ge=0,
        le=sampling.MAX_SEED,
        description="Draw with this seed to repeat an earlier sample; one is chosen when absent.",
    )


def check_period(period_from: datetime, period_to: datetime, groups: list[str]) -> None:
    """The period and group scope rules shared by packages and auditor reports."""
    if period_from >= period_to:
        raise ValueError("from must be before to")
    for group in groups:
        if not group or group.strip("/") != group or len(group) > 255:
            raise ValueError("groups are full paths without leading or trailing slashes")
    if len({group.lower() for group in groups}) != len(groups):
        raise ValueError("groups must be distinct")


class PackageRequest(BaseModel):
    """The period, scope and sample of a package."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    period_from: AwareDatetime = Field(alias="from", description="Period start (inclusive).")
    period_to: AwareDatetime = Field(
        alias="to", description="Period end (exclusive); results are as of this moment."
    )
    framework: FrameworkId | None = None
    control_id: str | None = Field(None, min_length=1, max_length=20)
    groups: list[str] = Field(
        default_factory=list,
        max_length=MAX_GROUPS,
        description="Group full paths: projects in these groups and their subgroups.",
    )
    sample: SampleRequest
    report: FrameworkId | None = Field(
        None,
        description="Add report.pdf, the auditor report for this framework over the same period "
        "and groups (docs/AUDIT_EVIDENCE.md#auditor-report).",
    )

    @model_validator(mode="after")
    def _valid(self) -> "PackageRequest":
        check_period(self.period_from, self.period_to, self.groups)
        if (self.framework is None) != (self.control_id is None):
            raise ValueError("framework and control_id go together")
        return self

    def described(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude={"sample"}, exclude_none=True)


class PackageConflict(Exception):
    """The package cannot be built for this period."""

    def __init__(self, code: str, message: str, reasons: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.reasons = reasons or []


class EvidencePackage(EvidenceExport):
    """One package, bound to a read-only snapshot. Call :meth:`plan`, then :meth:`stream` once."""

    FORMAT = FORMAT
    JSONL = ("observations", "change_evidence")
    PREFIX = "baluarte-evidence-package"

    def __init__(
        self,
        engine: Engine,
        settings: GitLabSettings,
        request: PackageRequest,
        export_id: str,
        seed: int,
        requested_by: str | None = None,
        workspace: Mapping[str, Any] | None = None,
        reader: bundle.Reader | None = None,
    ) -> None:
        scope = ExportScope.model_validate(
            {
                "framework": request.framework,
                "control_id": request.control_id,
                "since": request.period_from,
                "until": request.period_to,
            }
        )
        super().__init__(
            engine,
            settings,
            scope,
            "csv",
            export_id,
            requested_by=requested_by,
            workspace=workspace,
        )
        self.request = request
        self.seed = seed
        self.to: datetime = request.period_to
        try:
            # Monitoring scope and the evaluation run as they stood at the period's end.
            self.coverage = coverage(self.db, self.instance_id, self.to)
            self.run = run_at(self.db, self.instance_id, self.to)
        except BaseException:
            self.db.close()
            raise
        self.population: list[int] = []
        self.sampled: list[int] = []
        self.reader = reader or bundle.Reader(user_id=None, reviewer=False)
        self.records = bundle.Bundle()
        self.gap_report: gaps.GapReport | None = None
        self.own_gap_report: gaps.GapReport | None = None
        self.gap_refusal: str | None = None

    # Scope ----------------------------------------------------------------------------------

    def _group_paths(self, column: Any) -> ColumnElement[bool]:
        path = func.lower(column)
        return or_(
            *(
                or_(path == group.lower(), path.like(_like_prefix(group), escape="\\"))
                for group in self.request.groups
            )
        )

    def _project_scope(self) -> list[ColumnElement[bool]]:
        conditions = super()._project_scope()
        if self.request.groups:
            conditions.append(self._group_paths(GitLabProject.path_with_namespace))
        return conditions

    def _group_scope(self) -> list[ColumnElement[bool]] | None:
        conditions = super()._group_scope()
        if conditions is not None and self.request.groups:
            conditions.append(self._group_paths(GitLabGroup.full_path))
        return conditions

    def _control_types(self) -> list[str] | None:
        if self.scope.framework is None or self.scope.control_id is None:
            return None
        if self._mapped_types is None:
            mapping = effective_mapping(self.db, self.to)
            self._mapped_types = mapping.rule_types(self.scope.framework, self.scope.control_id)
        return self._mapped_types

    def _check_targets(self) -> None:
        super()._check_targets()
        if self.to > self.generated_at:
            raise PackageConflict(
                "period_not_over",
                "The period has not ended yet",
                [f"to is after the database clock ({_ts(self.generated_at)})"],
            )
        if self.run is None:
            raise PackageConflict(
                "no_evaluation_run",
                "No evaluation run had finished by the end of the period",
                ["Results are as of the period's end, so a package needs one."],
            )
        if self.request.groups:
            known = {
                path.lower()
                for path in self.db.scalars(
                    select(GitLabGroup.full_path).where(
                        GitLabGroup.instance_id == (self.instance_id or 0),
                        func.lower(GitLabGroup.full_path).in_(
                            [group.lower() for group in self.request.groups]
                        ),
                    )
                )
            }
            missing = [group for group in self.request.groups if group.lower() not in known]
            if missing:
                raise ScopeError(f"Groups not in the inventory: {', '.join(missing[:10])}")

    def check(self) -> None:
        """The package's checks without counting rows (groups in the inventory, the period
        over, an evaluation run by its end); raises :class:`PackageConflict` or
        :class:`ScopeError`. The auditor report uses it to read the same snapshot."""
        self._check_targets()

    def _evaluation_conditions(self) -> list[ColumnElement[bool]]:
        conditions = self._monitored_scope()
        conditions.append(Evaluation.evaluation_run_id == (self.run.id if self.run else 0))
        types = self._control_types()
        if types is not None:
            conditions.append(Evaluation.rule_type.in_(types))
        return conditions

    def _change_conditions(self) -> list[ColumnElement[bool]]:
        return [
            *self._monitored_scope(),
            ChangeRecord.changed_at >= self.request.period_from,
            ChangeRecord.changed_at < self.to,
        ]

    def plan(self) -> dict[str, int]:
        counts = super().plan()
        self.population = list(
            self.db.scalars(
                select(ChangeRecord.id)
                .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
                .where(*self._change_conditions(), ChangeRecord.kind.in_(sampling.SAMPLED_KINDS))
            )
        )
        self.sampled = sampling.draw(self.population, self.request.sample.size, self.seed)
        counts["changes"] = self._count(
            select(ChangeRecord.id)
            .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
            .where(*self._change_conditions())
            .subquery(),
            [],
        )
        counts["change_sample"] = len(self.sampled)
        self._load_evidence()
        counts["framework_versions"] = len(self.records.framework_versions)
        counts["assessments"] = len(self.records.assessments)
        if self.records.reviews:
            counts["control_reviews"] = len(self.records.reviews)
        counts["assessment_evidence"] = len(self.records.citations)
        counts["evidence_items"] = len(self.records.items)
        if self._gap_reports:
            counts["evidence_gaps"] = sum(len(r.controls) for r in self._gap_reports)
        self._load_change_sets()
        bundle.mark_change_sets(self.records, {row.id for row in self._sets})
        counts["change_sets"] = len(self._sets)
        counts["change_set_items"] = sum(len(rows) for rows in self._set_rows.values())
        return counts

    # Evidence management -----------------------------------------------------------

    def period_days(self) -> tuple[date, date]:
        """The period as dates: its first day, and the last day it includes (``to`` exclusive)."""
        return self.request.period_from.date(), (self.to - timedelta(microseconds=1)).date()

    def _load_evidence(self) -> None:
        first, last = self.period_days()
        framework = self.request.framework
        self.records = bundle.collect(
            self.db,
            reader=self.reader,
            today=last,
            period=(first, last),
            framework=self.request.report or framework,
            controls=[(framework, self.request.control_id)]
            if framework is not None and self.request.control_id is not None
            else None,
        )
        self._observation_ids.update(self.records.observation_ids)
        named = framework or self.request.report
        if named is not None:
            try:
                self.gap_report = gaps.report(self.db, named, None, first, last)
            except EvidenceRefused as error:
                self.gap_refusal = str(error)
        try:
            mine = gaps.own_report(self.db, first, last, maps_to_framework=named)
        except EvidenceRefused as error:
            self.gap_refusal = str(error)
        else:
            self.own_gap_report = mine if mine.controls else None

    @property
    def _gap_reports(self) -> list[gaps.GapReport]:
        return [r for r in (self.gap_report, self.own_gap_report) if r is not None]

    def framework_versions(self) -> Iterator[dict[str, Any]]:
        yield from (_safe(row) for row in self.records.framework_versions)

    def assessments(self) -> Iterator[dict[str, Any]]:
        yield from (_safe(row) for row in self.records.assessments)

    def control_reviews(self) -> Iterator[dict[str, Any]]:
        yield from (_safe(row) for row in self.records.reviews)

    def assessment_evidence(self) -> Iterator[dict[str, Any]]:
        yield from (_safe(row) for row in self.records.citations)

    def evidence_items(self) -> Iterator[dict[str, Any]]:
        yield from (_safe(row) for row in self.records.items)

    def evidence_gaps(self) -> Iterator[dict[str, Any]]:
        for found in self._gap_reports:
            yield from (_safe(row) for row in bundle.gap_rows(found))

    # Change sets ----------------------------------------------------------------------

    def _load_change_sets(self) -> None:
        """The change sets active in the period, restricted to projects in scope, and every
        change set an included assessment cites."""
        in_scope = set(self.db.scalars(select(GitLabProject.id).where(*self._project_scope())))
        rows: dict[int, list[dict[str, Any]]] = {}
        sets = []
        active = records.active_between(self.db, self.request.period_from, self.to)
        known = {row.id for row in active}
        wanted = self.records.change_set_ids - known
        if wanted:
            active = [
                *active,
                *self.db.scalars(
                    select(TemplateChangeSet)
                    .where(TemplateChangeSet.id.in_(wanted))
                    .order_by(TemplateChangeSet.id)
                ),
            ]
        items = records.items_of(self.db, [row.id for row in active])
        progress = {(i.change_set_id, i.project_id, i.setting): i for i in items}
        for row in active:
            if row.instance_id != self.instance_id:
                continue
            found = []
            for target in row.document.get("targets", []):
                project = target["project"]
                if project["id"] not in in_scope:
                    continue
                for change in target.get("changes", []):
                    item = progress.get((row.id, project["id"], change["key"]))
                    found.append(
                        {
                            "change_set_id": row.id,
                            "project_gitlab_id": project["gitlab_id"],
                            "project_path": project["path"],
                            "setting": change["key"],
                            "kind": "change",
                            "before": _dumps(change["before"]),
                            "after": _dumps(change["after"]),
                            "reason": None,
                            "status": item.status if item else "not_applied",
                            "attempts": item.attempts if item else 0,
                            "message": item.message if item else None,
                            "finished_at": _ts(item.finished_at) if item else None,
                            "rollback_status": item.rollback_status if item else None,
                            "rolled_back_at": _ts(item.rolled_back_at) if item else None,
                        }
                    )
                for skip in target.get("skipped", []):
                    found.append(
                        {
                            "change_set_id": row.id,
                            "project_gitlab_id": project["gitlab_id"],
                            "project_path": project["path"],
                            "setting": skip["key"],
                            "kind": "skipped",
                            "before": None,
                            "after": None,
                            "reason": f"{skip['code']}: {skip['reason']}",
                            "status": "skipped",
                            "attempts": 0,
                            "message": None,
                            "finished_at": None,
                            "rollback_status": None,
                            "rolled_back_at": None,
                        }
                    )
            if found or row.id in self.records.change_set_ids:
                sets.append(row)
                rows[row.id] = found
        self._sets = sets
        self._set_rows = rows
        self._set_runs = records.runs_of(self.db, [row.id for row in sets])

    def change_sets(self) -> Iterator[dict[str, Any]]:
        mapping = effective_mapping(self.db, self.to)

        def user(user_id: int | None) -> str | None:
            return f"user:{user_id}" if user_id is not None else None

        for row in self._sets:
            source = row.document.get("source", {})
            kind = (
                "effective"
                if source.get("effective")
                else "topics"
                if source.get("topics")
                else "template"
                if source.get("template")
                else "settings"
            )
            links = records.control_links(mapping, records.settings_of(row.document))
            yield _safe(
                {
                    "id": row.id,
                    "title": row.title,
                    "state": row.state,
                    "rationale": row.rationale,
                    "source_kind": kind,
                    "template_versions": ";".join(records.template_versions(row.document)),
                    "selection": _dumps(row.document.get("selection")),
                    "sensitive": row.sensitive,
                    "targets": row.targets,
                    "changes": row.changes,
                    "skipped": row.skipped,
                    "requested_by": user(row.created_by_user_id) or "system",
                    "created_at": _ts(row.created_at),
                    "first_approved_by": user(row.first_approved_by_user_id),
                    "first_approved_at": _ts(row.first_approved_at),
                    "decided_by": user(row.decided_by_user_id),
                    "decided_at": _ts(row.decided_at),
                    "decision_note": row.decision_note,
                    "development_decision": row.development_decision,
                    "runs": _dumps(
                        [
                            {
                                "kind": run.kind,
                                "by": user(run.user_id),
                                "started_at": _ts(run.started_at),
                                "stage_targets": run.stage_targets,
                                "development_execution": run.development_execution,
                            }
                            for run in self._set_runs.get(row.id, [])
                        ]
                    ),
                    "cancelled_by": user(row.cancelled_by_user_id),
                    "cancelled_at": _ts(row.cancelled_at),
                    "finished_at": _ts(row.finished_at),
                    "controls": ";".join(f"{link.framework}:{link.control_id}" for link in links),
                    "digest": row.digest,
                }
            )

    def change_set_items(self) -> Iterator[dict[str, Any]]:
        for row in self._sets:
            for item in self._set_rows[row.id]:
                yield _safe(item)

    # Rows -----------------------------------------------------------------------------------

    def findings(self) -> Iterator[dict[str, Any]]:
        """Findings as they stood at the period's end."""
        if self.run is None:
            return
        statement = (
            select(Finding, GitLabProject)
            .join(GitLabProject, GitLabProject.id == Finding.project_id)
            .where(*self._monitored_scope(), Finding.first_seen_at <= self.to)
        )
        types = self._control_types()
        if types is not None:
            typed = aliased(Evaluation)
            statement = statement.where(
                select(typed.id)
                .where(typed.id == Finding.latest_evaluation_id, typed.rule_type.in_(types))
                .exists()
            )
        last = 0
        while True:
            chunk = list(
                self.db.execute(
                    statement.where(Finding.id > last).order_by(Finding.id).limit(PAGE)
                ).all()
            )
            states = findings_at(self.db, chunk, self.to, self.run, self.coverage)
            for finding, project in chunk:
                at = states.get(finding.id)
                if at is None:
                    continue
                if at.latest.observation_id is not None:
                    self._observation_ids.add(at.latest.observation_id)
                self._observation_ids.update(at.latest.observation_ids or ())
                self._policy_ids.add(at.latest.policy_id)
                if at.exception is not None:
                    self._exception_ids.add(at.exception.id)
                yield _safe(
                    {
                        "id": finding.id,
                        "project_gitlab_id": project.gitlab_id,
                        "project_path": project.path_with_namespace,
                        "policy_name": finding.policy_name,
                        "policy_id": at.latest.policy_id,
                        "rule_id": finding.rule_id,
                        "severity": finding.severity,
                        "state": at.state,
                        "resolution": at.resolution,
                        "latest_outcome": at.latest.outcome,
                        "latest_evaluation_id": at.latest.id,
                        "latest_observation_id": at.latest.observation_id,
                        "first_seen_at": _ts(finding.first_seen_at),
                        "last_seen_at": _ts(min(finding.last_seen_at, at.latest.evaluated_at)),
                        "resolved_at": _ts(finding.resolved_at)
                        if at.state == "resolved"
                        and finding.resolved_at is not None
                        and finding.resolved_at <= self.to
                        else None,
                        "exception_id": at.exception.id if at.exception else None,
                    }
                )
            if len(chunk) < PAGE:
                return
            last = chunk[-1][0].id

    def changes(self) -> Iterator[dict[str, Any]]:
        sampled = set(self.sampled)
        statement = (
            select(
                ChangeRecord,
                GitLabProject.gitlab_id,
                GitLabProject.path_with_namespace,
                Observation.payload,
                Observation.payload_digest,
                ChangeRecord.id,
            )
            .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
            .join(Observation, Observation.id == ChangeRecord.observation_id)
            .where(*self._change_conditions())
        )
        for record, gitlab_id, path, payload, digest, _ in self._pages(statement, ChangeRecord.id):
            yield _safe(
                {
                    "id": record.id,
                    "kind": record.kind,
                    "project_gitlab_id": gitlab_id,
                    "project_path": path,
                    "iid": record.iid,
                    "deployment_id": record.deployment_id,
                    "sha": record.sha,
                    "title": (payload or {}).get("title"),
                    "changed_at": _ts(record.changed_at),
                    "outcome": record.outcome,
                    "reasons": list(record.reasons),
                    "complete": record.complete,
                    "observation_id": record.observation_id,
                    "payload_digest": digest,
                    "sampled": record.id in sampled,
                }
            )

    def change_sample(self) -> Iterator[dict[str, Any]]:
        rows = {
            record.id: (record, path)
            for record, path in self.db.execute(
                select(ChangeRecord, GitLabProject.path_with_namespace)
                .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
                .where(ChangeRecord.id.in_(self.sampled))
            ).all()
        }
        for position, change_id in enumerate(self.sampled, start=1):
            record, path = rows[change_id]
            yield _safe(
                {
                    "position": position,
                    "change_id": change_id,
                    "kind": record.kind,
                    "project_path": path,
                    "iid": record.iid,
                    "sha": record.sha,
                    "outcome": record.outcome,
                }
            )

    def post_merge_reviews(self) -> Iterator[dict[str, Any]]:
        statement = (
            select(
                PostMergeReview,
                ChangeRecord,
                GitLabProject.gitlab_id,
                GitLabProject.path_with_namespace,
                Observation.payload,
                PostMergeReview.id,
            )
            .join(ChangeRecord, ChangeRecord.id == PostMergeReview.change_record_id)
            .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
            .join(Observation, Observation.id == ChangeRecord.observation_id)
            .where(*self._change_conditions())
        )
        for review, record, gitlab_id, path, payload, _ in self._pages(
            statement, PostMergeReview.id
        ):
            facts = payload or {}
            yield _safe(
                {
                    "id": review.id,
                    "change_id": record.id,
                    "kind": record.kind,
                    "project_gitlab_id": gitlab_id,
                    "project_path": path,
                    "iid": record.iid,
                    "sha": record.sha,
                    "author": facts.get("author"),
                    "merged_by": facts.get("merged_by"),
                    "changed_at": _ts(record.changed_at),
                    "reviewer": review.reviewer,
                    "reviewer_user_id": review.reviewer_user_id,
                    "reviewer_usernames": list(review.reviewer_usernames),
                    "reviewed_at": _ts(review.reviewed_at),
                    "days_after_merge": round(
                        (review.reviewed_at - record.changed_at).total_seconds() / 86400, 2
                    ),
                    "note": review.note,
                    "digest": review.digest,
                    "digest_valid": post_merge.verified(review),
                }
            )

    def _compensating_links(self) -> list[CompensatingControl]:
        if not hasattr(self, "_links"):
            self._links = list(
                self.db.scalars(
                    select(CompensatingControl)
                    .where(
                        CompensatingControl.created_at < self.to,
                        or_(
                            CompensatingControl.ended_at.is_(None),
                            CompensatingControl.ended_at > self.request.period_from,
                        ),
                    )
                    .order_by(CompensatingControl.id)
                )
            )
        return self._links

    def compensating_controls(self) -> Iterator[dict[str, Any]]:
        """Compensating control links of the period, judged at its end by the package's run."""
        links = self._compensating_links()
        found = own.compensations(self.db, self.instance_id, self.run, self.to)
        unsupported = {
            (policy, rule): count
            for policy, rule, count in self.db.execute(
                select(Evaluation.policy_name, Evaluation.rule_id, func.count())
                .join(GitLabProject, GitLabProject.id == Evaluation.project_id)
                .where(*self._evaluation_conditions(), Evaluation.outcome == "unsupported")
                .group_by(Evaluation.policy_name, Evaluation.rule_id)
            ).tuples()
        }
        keys = dict(
            self.db.execute(
                select(OwnControl.id, OwnControl.key).where(
                    OwnControl.id.in_({link.own_control_id for link in links})
                )
            )
            .tuples()
            .all()
        )
        for link in links:
            rule = (link.policy_name, link.rule_id)
            current = found.get(rule)
            if current is not None and current.link_id != link.id:
                current = None
            covered = current is not None and current.covered
            yield _safe(
                {
                    "id": link.id,
                    "policy_name": link.policy_name,
                    "rule_id": link.rule_id,
                    "own_control_key": keys[link.own_control_id],
                    "own_control_name": current.name if current else None,
                    "justification": link.justification,
                    "created_by": link.created_by,
                    "created_at": _ts(link.created_at),
                    "ended_by": link.ended_by,
                    "ended_at": _ts(link.ended_at),
                    "covered": covered,
                    "not_covered_because": (
                        current.reason if current else "the link had ended by the period's end"
                    ),
                    "compensated_results": unsupported.get(rule, 0) if covered else 0,
                }
            )

    def change_evidence(self) -> Iterator[dict[str, Any]]:
        """Every observation of each sampled change, oldest first."""
        for start in range(0, len(self.sampled), PAGE):
            records = self.db.execute(
                select(ChangeRecord, GitLabProject)
                .join(GitLabProject, GitLabProject.id == ChangeRecord.project_id)
                .where(ChangeRecord.id.in_(self.sampled[start : start + PAGE]))
                .order_by(ChangeRecord.id)
            ).all()
            for record, project in records:
                for observation in reversed(history(self.db, record, project.gitlab_id)):
                    payload = observation.payload
                    withheld = payload is not None and redact_value(payload) != payload
                    row = _safe(
                        {
                            "change_id": record.id,
                            "id": observation.id,
                            "project_gitlab_id": project.gitlab_id,
                            "project_path": project.path_with_namespace,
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
                    row["payload"] = None if withheld else payload
                    yield row

    def sections(self) -> list[tuple[str, Callable[[], Iterator[dict[str, Any]]]]]:
        found = super().sections()
        at = [name for name, _ in found].index("observations")
        return [
            *found[:at],
            ("changes", self.changes),
            ("change_sample", self.change_sample),
            ("post_merge_reviews", self.post_merge_reviews),
            ("change_evidence", self.change_evidence),
            ("change_sets", self.change_sets),
            ("change_set_items", self.change_set_items),
            ("framework_versions", self.framework_versions),
            ("assessments", self.assessments),
            *([("control_reviews", self.control_reviews)] if self.records.reviews else []),
            *(
                [("compensating_controls", self.compensating_controls)]
                if self._compensating_links()
                else []
            ),
            ("assessment_evidence", self.assessment_evidence),
            ("evidence_items", self.evidence_items),
            *([("evidence_gaps", self.evidence_gaps)] if self._gap_reports else []),
            *found[at:],
        ]

    def columns(self, name: str) -> tuple[str, ...]:
        return PACKAGE_COLUMNS.get(name) or COLUMNS[name]

    # Manifest -------------------------------------------------------------------------------

    def metadata(self) -> dict[str, Any]:
        meta = super().metadata()
        meta["scope"] = self.request.described()
        meta["period"] = {
            "from": _ts(self.request.period_from),
            "to": _ts(self.to),
        }
        meta["sample"] = {"size": len(self.sampled), "seed": self.seed}
        return meta

    def readme(self, meta: dict[str, Any]) -> str:
        return README.format(
            export_id=self.export_id,
            generated_at=meta["generated_at"],
            instance=meta["instance"],
            format=FORMAT,
            period_from=meta["period"]["from"],
            period_to=meta["period"]["to"],
            run_id=self.run.id if self.run else None,
            run_finished=_ts(self.run.finished_at) if self.run else None,
            scope=_dumps(meta["scope"]),
            sample_size=len(self.sampled),
            population=len(self.population),
            seed=self.seed,
            population_statement=textwrap.fill(manifest.population(meta)["statement"], width=92),
            report=REPORT_LINE if self.request.report is not None else "",
        )

    def attachments(self) -> list[tuple[str, Callable[[], bytes]]]:
        """Each included evidence item's file, and ``report.pdf`` when the request asks for
        the auditor report."""
        found: list[tuple[str, Callable[[], bytes]]] = [
            (f"{bundle.FILES_DIR}{sha}", self._file(sha)) for sha in self.records.files
        ]
        framework = self.request.report
        if framework is None:
            return found
        # Imported here: the report module builds on this one.
        from baluarte.evidence.report import ReportBuilder

        def build() -> bytes:
            return ReportBuilder(self, framework, self.export_id).pdf()

        return [*found, ("report.pdf", build)]

    def _file(self, sha: str) -> Callable[[], bytes]:
        def read() -> bytes:
            return bytes(self.db.get_one(CapturedFile, sha).content)

        return read

    def _control_mapping(self) -> dict[str, Any]:
        return mapping_summary(self.db, self.to)

    def exclusions_at_end(self) -> list[ScopeExclusion]:
        """The exclusions from monitoring in force at the period's end, oldest first."""
        return list(
            self.db.scalars(
                select(ScopeExclusion)
                .where(
                    ScopeExclusion.instance_id == (self.instance_id or 0),
                    ScopeExclusion.state.in_(("active", "ended")),
                    ScopeExclusion.decided_at <= self.to,
                    or_(ScopeExclusion.ended_at.is_(None), ScopeExclusion.ended_at > self.to),
                )
                .order_by(ScopeExclusion.id)
            )
        )

    def _monitoring_scope(self) -> dict[str, Any]:
        """The exclusions in force at the period's end."""
        rows = self.exclusions_at_end()
        excluded = self._count(
            GitLabProject, [*self._project_scope(), self.coverage.project_excluded()]
        )
        return {
            "as_of": _ts(self.to),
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

    def _history_gaps(self) -> dict[str, Any]:
        """Monitored projects whose change history starts after the period does."""
        rows = self.db.execute(
            select(GitLabProject.path_with_namespace, ChangeCursor.history_since)
            .join(ChangeCursor, ChangeCursor.project_id == GitLabProject.id)
            .where(*self._monitored_scope(), ChangeCursor.history_since > self.request.period_from)
            .order_by(GitLabProject.path_with_namespace)
        ).all()
        uncollected = self._count(
            GitLabProject,
            [
                *self._monitored_scope(),
                ~select(ChangeCursor.project_id)
                .where(ChangeCursor.project_id == GitLabProject.id)
                .exists(),
            ],
        )
        return {
            "projects_starting_later": len(rows),
            "projects": [
                {"project_path": path, "history_since": _ts(since)}
                for path, since in rows[:MAX_LISTED]
            ],
            "projects_truncated": len(rows) > MAX_LISTED,
            "projects_never_collected": uncollected,
        }

    def _package(self) -> dict[str, Any] | None:
        return {
            "format": FORMAT,
            "period": {"from": _ts(self.request.period_from), "to": _ts(self.to)},
            "evaluation_run": {
                "id": self.run.id if self.run else None,
                "finished_at": _ts(self.run.finished_at) if self.run else None,
            },
            "scope": self.request.described(),
            "sample": {
                "requested_size": self.request.sample.size,
                "size": len(self.sampled),
                "seed": self.seed,
                "seed_chosen_by": "requester"
                if self.request.sample.seed is not None
                else "baluarte",
                "algorithm": sampling.ALGORITHM,
                "kinds": list(sampling.SAMPLED_KINDS),
                "population": len(self.population),
                "change_ids": self.sampled,
            },
            "change_history": self._history_gaps(),
            "evidence_management": {
                **self.records.summary(),
                "evidence_gaps": {
                    "framework": self.gap_report.framework,
                    "framework_version": self.gap_report.version,
                    "controls": len(self.gap_report.controls),
                    "by_gap": gaps.summary(self.gap_report.controls),
                }
                if self.gap_report is not None
                else None,
                "evidence_gaps_refused": self.gap_refusal,
                "own_evidence_gaps": {
                    "maps_to_framework": self.request.framework or self.request.report,
                    "controls": len(self.own_gap_report.controls),
                    "by_gap": gaps.summary(self.own_gap_report.controls),
                }
                if self.own_gap_report is not None
                else None,
            },
            "limitations": [*LIMITATIONS, *bundle.LIMITATIONS],
        }
