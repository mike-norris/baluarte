"""The organization's own controls (ADR-0030, M27.3, docs/OWN_CONTROLS.md).

Reading needs ``findings:read``. Adding a control or a version, and approving or rejecting one,
need ``policy:write``; a version is decided by someone other than its proposer.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte.api.uploads import read_upload
from baluarte.api.v1.controls import (
    ApproveIn,
    AsOf,
    CountsOut,
    Person,
    RejectIn,
    RuleOut,
    _instance_id,
    _own_change,
    counts_out,
    rule_out,
)
from baluarte.auth.dependencies import Principal, database, require
from baluarte.auth.roles import Permission
from baluarte.compliance.catalogue import FrameworkId
from baluarte.controls import compensating, own
from baluarte.controls.catalogue import control
from baluarte.controls.own import Actor, ChangeConflict, Draft, NotAllowed, OwnConflict
from baluarte.controls.posture import ControlStatus
from baluarte.db.models import (
    MAX_EVIDENCE_REF,
    MAX_JUSTIFICATION,
    MAX_OWN_CONTROL_DESCRIPTION,
    MAX_OWN_CONTROL_KEY,
    MAX_OWN_CONTROL_NAME,
    MAX_OWN_CONTROL_OWNER,
    MIN_JUSTIFICATION,
    CompensatingControl,
    OwnControlVersion,
)
from baluarte.policy.changes import review_required
from baluarte.spreadsheet import MAX_BYTES, MAX_ROWS, Unreadable, read_table
from baluarte.users import display_names

router = APIRouter(tags=["own controls"])


class FrameworkControlRef(BaseModel):
    framework: FrameworkId
    control_id: Annotated[str, Field(min_length=1, max_length=20)]
    title: str | None = Field(None, description="The catalogue's title (read only)")


class VersionIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=MAX_OWN_CONTROL_NAME)]
    description: Annotated[str, Field(max_length=MAX_OWN_CONTROL_DESCRIPTION)] | None = None
    owner: Annotated[str, Field(max_length=MAX_OWN_CONTROL_OWNER)] | None = Field(
        None, description="The owner's title or team"
    )
    accountable_user_id: int | None = Field(
        None, gt=0, description="The person asked to review the control (a Baluarte account)"
    )
    frequency: own.Frequency | None = Field(None, description="How often the control is checked")
    rule_types: list[Annotated[str, Field(max_length=100)]] = Field(
        default=[],
        max_length=50,
        description="Baseline rule types whose results decide whether the control is met",
    )
    framework_controls: list[FrameworkControlRef] = Field(
        default=[],
        max_length=100,
        description="Framework controls it maps to: a crosswalk for reports; it never changes "
        "the control's status",
    )
    status_kind: own.StatusKind | None = Field(
        None,
        description="`manual`: met outside Baluarte (needs `evidence_ref`); `not_applicable`: out "
        "of scope. Both need `review_by`, at most 365 days ahead.",
    )
    evidence_ref: Annotated[str, Field(max_length=MAX_EVIDENCE_REF)] | None = None
    review_by: date | None = None
    retired: bool = False
    justification: (
        Annotated[str, Field(min_length=MIN_JUSTIFICATION, max_length=MAX_JUSTIFICATION)] | None
    ) = Field(None, description="Required when the version changes what counts as met")

    @model_validator(mode="after")
    def _status(self) -> "VersionIn":
        if self.status_kind is None and (self.review_by or self.evidence_ref):
            raise ValueError("review_by and evidence_ref belong to a status_kind")
        return self

    def draft(self) -> Draft:
        return Draft(
            name=self.name,
            description=self.description,
            owner=self.owner,
            accountable_user_id=self.accountable_user_id,
            frequency=self.frequency,
            rule_types=tuple(self.rule_types),
            framework_controls=tuple((f.framework, f.control_id) for f in self.framework_controls),
            status_kind=self.status_kind,
            evidence_ref=self.evidence_ref,
            review_by=self.review_by,
            retired=self.retired,
            justification=self.justification,
        )


class ControlIn(VersionIn):
    key: Annotated[
        str,
        Field(
            min_length=1,
            max_length=MAX_OWN_CONTROL_KEY,
            pattern=r"^\S(.*\S)?$",
            description="The organization's own control ID, such as AC-01; it never changes",
        ),
    ]


class TableOut(BaseModel):
    rows: list[list[str]] = Field(description="The first sheet's rows, headings first")


class ImportIn(BaseModel):
    controls: list[ControlIn] = Field(
        min_length=1,
        max_length=MAX_ROWS,
        description="One per row; a row's own `justification` is ignored",
    )
    justification: (
        Annotated[str, Field(min_length=MIN_JUSTIFICATION, max_length=MAX_JUSTIFICATION)] | None
    ) = Field(None, description="Goes on every version that changes what counts as met")
    dry_run: bool = Field(False, description="Report what would happen and change nothing")


class ReasonOut(BaseModel):
    code: str
    message: str


class ImportedOut(BaseModel):
    key: str
    action: Literal["add", "change", "unchanged"]
    changes_met: bool
    state: own.VersionState | None = Field(
        description="The new version's state: `proposed` when it waits for review"
    )
    reasons: list[ReasonOut]


class ImportOut(BaseModel):
    applied: bool
    rows: list[ImportedOut]


class AccountableOut(BaseModel):
    user_id: int
    display_name: str | None


class VersionOut(BaseModel):
    id: int
    version: int
    state: own.VersionState
    name: str
    description: str | None
    owner: str | None
    accountable_user_id: int | None
    accountable: AccountableOut | None = Field(description="The person asked to review the control")
    frequency: own.Frequency | None
    rule_types: list[str]
    framework_controls: list[FrameworkControlRef]
    status_kind: own.StatusKind | None
    evidence_ref: str | None
    review_by: date | None
    retired: bool
    justification: str | None
    review_required: bool
    self_approved: bool
    proposed_by: Person
    proposed_at: datetime
    decided_by: Person | None
    decided_at: datetime | None
    decision_note: str | None


class OwnControlOut(BaseModel):
    id: int
    key: str
    status: ControlStatus
    counts: CountsOut
    version: VersionOut
    pending: VersionOut | None = Field(description="A version waiting for review")


class OwnControlsPage(BaseModel):
    evaluation_run_id: int | None
    as_of: datetime | None = None
    review_required: bool
    controls: list[OwnControlOut]


class CompensatesIn(BaseModel):
    policy_name: Annotated[str, Field(min_length=1, max_length=200)]
    rule_id: Annotated[str, Field(min_length=1, max_length=200)]
    justification: Annotated[
        str, Field(min_length=MIN_JUSTIFICATION, max_length=MAX_JUSTIFICATION)
    ] = Field(description="How the control covers what the provider cannot report")


class CompensatesOut(BaseModel):
    id: int
    policy_name: str
    rule_id: str
    own_control_id: int
    justification: str
    created_by: Person
    created_at: datetime
    ended_by: Person | None
    ended_at: datetime | None


class OwnControlDetail(OwnControlOut):
    rules: list[RuleOut]
    versions: list[VersionOut] = Field(description="Every version, newest first")
    compensates: list[CompensatesOut] = Field(
        description="Baseline rules the control compensates for, open links first"
    )


def _framework_refs(pairs: list[list[str]]) -> list[FrameworkControlRef]:
    refs = []
    for framework, control_id in pairs:
        found = control(framework, control_id)
        refs.append(
            FrameworkControlRef(
                framework=framework,  # type: ignore[arg-type]
                control_id=control_id,
                title=found.title if found else None,
            )
        )
    return refs


def version_outs(db: Session, rows: list[OwnControlVersion]) -> list[VersionOut]:
    names = display_names(
        db,
        [r.proposed_by_user_id for r in rows]
        + [r.decided_by_user_id for r in rows]
        + [r.accountable_user_id for r in rows],
    )

    def person(actor: str | None, user_id: int | None) -> Person | None:
        if actor is None:
            return None
        return Person(actor=actor, user_id=user_id, display_name=names.get(user_id or 0))

    def accountable(user_id: int | None) -> AccountableOut | None:
        if user_id is None:
            return None
        return AccountableOut(user_id=user_id, display_name=names.get(user_id))

    return [
        VersionOut(
            id=r.id,
            version=r.version,
            state=r.state,  # type: ignore[arg-type]
            name=r.name,
            description=r.description,
            owner=r.owner,
            accountable_user_id=r.accountable_user_id,
            accountable=accountable(r.accountable_user_id),
            frequency=r.frequency,  # type: ignore[arg-type]
            rule_types=list(r.rule_types),
            framework_controls=_framework_refs(r.framework_controls),
            status_kind=r.status_kind,  # type: ignore[arg-type]
            evidence_ref=r.evidence_ref,
            review_by=r.review_by,
            retired=r.retired,
            justification=r.justification,
            review_required=r.review_required,
            self_approved=r.self_approved,
            proposed_by=person(r.proposed_by, r.proposed_by_user_id),  # type: ignore[arg-type]
            proposed_at=r.created_at,
            decided_by=person(r.decided_by, r.decided_by_user_id),
            decided_at=r.decided_at,
            decision_note=r.decision_note,
        )
        for r in rows
    ]


def _pending_by_control(db: Session) -> dict[int, OwnControlVersion]:
    rows = db.scalars(select(OwnControlVersion).where(OwnControlVersion.state == "proposed"))
    return {row.control_id: row for row in rows}


def _conflict(error: ChangeConflict) -> HTTPException:
    """409 with ``{code, message, reasons: [{code, message}]}``; ``code`` is the first reason."""
    if isinstance(error, OwnConflict):
        reasons = [{"code": r, "message": own.MESSAGES[r]} for r in error.reasons]
    else:
        reasons = [{"code": "not_proposed", "message": str(error)}]
    detail = {"code": reasons[0]["code"], "message": str(error), "reasons": reasons}
    return HTTPException(status.HTTP_409_CONFLICT, detail=detail)


def _actor(principal: Principal) -> Actor:
    return Actor(principal.user_id, principal.actor)


def _committed(db: Session, row: OwnControlVersion) -> VersionOut:
    db.commit()
    [out] = version_outs(db, [row])
    return out


def _outs(
    db: Session, found: own.OwnPostures, as_of: datetime | None
) -> list[tuple[own.OwnPosture, OwnControlOut]]:
    waiting = _pending_by_control(db) if as_of is None else {}
    rows = [item.version for item in found.controls] + list(waiting.values())
    by_id = {out.id: out for out in version_outs(db, rows)}
    return [
        (
            item,
            OwnControlOut(
                id=item.control.id,
                key=item.control.key,
                status=item.status,
                counts=counts_out(item.counts),
                version=by_id[item.version.id],
                pending=by_id[waiting[item.control.id].id] if item.control.id in waiting else None,
            ),
        )
        for item in found.controls
    ]


@router.get(
    "/own-controls",
    response_model=OwnControlsPage,
    summary="The organization's own controls with their status",
    description="Each control by the organization's own ID, with the version in force, a version "
    "waiting for review, and its status from the latest successful evaluation run: met when "
    "every result of its rule types passes. Framework controls are a crosswalk and do not change "
    "the status. Retired controls are left out.",
)
def list_own_controls(
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
    as_of: AsOf = None,
) -> OwnControlsPage:
    found = own.posture(db, _instance_id(db), as_of=as_of)
    return OwnControlsPage(
        evaluation_run_id=found.evaluation_run_id,
        as_of=as_of,
        review_required=review_required(db),
        controls=[out for _, out in _outs(db, found, as_of)],
    )


@router.get(
    "/own-controls/{control_id}",
    response_model=OwnControlDetail,
    summary="One own control with its rules and every version",
    responses={404: {"description": "No such control"}},
)
def get_own_control(
    control_id: Annotated[int, Path(gt=0)],
    _: Annotated[Principal, Depends(require(Permission.FINDINGS_READ))],
    db: Annotated[Session, Depends(database)],
) -> OwnControlDetail:
    found = own.posture(db, _instance_id(db), include_retired=True)
    match = [pair for pair in _outs(db, found, None) if pair[0].control.id == control_id]
    if not match:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such control")
    [(item, out)] = match
    history = list(
        db.scalars(
            select(OwnControlVersion)
            .where(OwnControlVersion.control_id == control_id)
            .order_by(OwnControlVersion.version.desc())
        )
    )
    return OwnControlDetail(
        **out.model_dump(),
        rules=[rule_out(r) for r in item.rules],
        versions=version_outs(db, history),
        compensates=compensates_outs(db, compensating.for_control(db, control_id)),
    )


def compensates_outs(db: Session, rows: list[CompensatingControl]) -> list[CompensatesOut]:
    names = display_names(
        db, [r.created_by_user_id for r in rows] + [r.ended_by_user_id for r in rows]
    )

    def person(actor: str, user_id: int | None) -> Person:
        return Person(actor=actor, user_id=user_id, display_name=names.get(user_id or 0))

    return [
        CompensatesOut(
            id=r.id,
            policy_name=r.policy_name,
            rule_id=r.rule_id,
            own_control_id=r.own_control_id,
            justification=r.justification,
            created_by=person(r.created_by, r.created_by_user_id),
            created_at=r.created_at,
            ended_by=person(r.ended_by, r.ended_by_user_id) if r.ended_by is not None else None,
            ended_at=r.ended_at,
        )
        for r in rows
    ]


def _refused(error: compensating.Refused) -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT, detail={"code": "refused", "message": str(error)}
    )


@router.post(
    "/own-controls/{control_id}/compensates",
    response_model=CompensatesOut,
    status_code=status.HTTP_201_CREATED,
    summary="Make the control a baseline rule's compensating control",
    description="While the control is met (or recorded as met elsewhere), is not retired and has "
    "no overdue review, the rule's `unsupported` results count as compensated instead of "
    "unknown. One open link per rule. Requires the `X-CSRF-Token` header. Audited as "
    "`compensating_control.linked`.",
    responses={
        404: {"description": "No such control"},
        409: {"description": "The control is retired, the rule is unknown or already linked"},
    },
)
def link_compensating_control(
    control_id: Annotated[int, Path(gt=0)],
    body: CompensatesIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> CompensatesOut:
    try:
        row = compensating.link(
            db, control_id, body.policy_name, body.rule_id, body.justification, _actor(principal)
        )
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such control") from None
    except compensating.Refused as error:
        raise _refused(error) from None
    db.commit()
    [out] = compensates_outs(db, [row])
    return out


@router.post(
    "/compensating-controls/{link_id}/end",
    response_model=CompensatesOut,
    summary="End a compensating control link",
    description="The rule's `unsupported` results are unknown again. Requires the "
    "`X-CSRF-Token` header. Audited as `compensating_control.ended`.",
    responses={
        404: {"description": "No such link"},
        409: {"description": "The link has already ended"},
    },
)
def end_compensating_control(
    link_id: Annotated[int, Path(gt=0)],
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> CompensatesOut:
    try:
        row = compensating.end(db, link_id, _actor(principal))
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such link") from None
    except compensating.Refused as error:
        raise _refused(error) from None
    db.commit()
    [out] = compensates_outs(db, [row])
    return out


@router.post(
    "/own-controls",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add an own control",
    description="Adds a control with the organization's own ID and its first version. A version "
    "with rule types or a status record changes what counts as met: it needs a `justification`, "
    "and while review is required it waits for someone else's approval. Requires the "
    "`X-CSRF-Token` header. Audited as `own_control.changed`.",
    responses={409: {"description": "The ID is taken, or the version conflicts"}},
)
def create_own_control(
    body: ControlIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> VersionOut:
    try:
        row = own.create(db, body.key, body.draft(), _actor(principal))
    except ChangeConflict as error:
        raise _conflict(error) from None
    return _committed(db, row)


@router.post(
    "/own-controls/import/read",
    response_model=TableOut,
    summary="Read a spreadsheet of controls",
    description="The request body is the file itself (`Content-Type: application/octet-stream`), "
    "a CSV or Excel (.xlsx) file of at most 2 MiB, with its name in `filename`. Returns the first "
    "sheet's rows as text, dates as ISO dates; nothing is stored. Requires the `X-CSRF-Token` "
    "header.",
    responses={
        413: {"description": "Larger than 2 MiB"},
        422: {"description": "Empty, or not a CSV or .xlsx file"},
    },
)
async def read_own_control_table(
    request: Request,
    _: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> TableOut:
    content = await read_upload(request, MAX_BYTES, "A spreadsheet is at most 2 MiB")
    try:
        return TableOut(rows=read_table(content, filename))
    except Unreadable as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None


@router.post(
    "/own-controls/import",
    response_model=ImportOut,
    summary="Import own controls",
    description="Adds a control for each new ID and a version for each changed one; a row the "
    "same as the version in force is left alone and controls not listed are untouched. All or "
    "nothing: when any row conflicts, nothing changes and the answer is 409 with every row in "
    "`detail.rows`. With `dry_run`, says what would happen and changes nothing. Requires the "
    "`X-CSRF-Token` header. Audited as `own_control.changed` per version.",
    responses={409: {"description": "A row conflicts; nothing was imported"}},
)
def import_own_controls(
    body: ImportIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> ImportOut:
    results = own.import_rows(
        db, [(c.key, c.draft()) for c in body.controls], body.justification, _actor(principal)
    )
    rows = [
        ImportedOut(
            key=r.key,
            action=r.action,
            changes_met=r.changes_met,
            state=r.state,
            reasons=[ReasonOut(code=c, message=own.MESSAGES[c]) for c in r.reasons],
        )
        for r in results
    ]
    refused = any(r.reasons for r in results)
    if body.dry_run or refused:
        db.rollback()
    if body.dry_run:
        return ImportOut(applied=False, rows=rows)
    if refused:
        detail = {
            "code": "import_refused",
            "message": "Nothing was imported: some rows conflict.",
            "rows": [row.model_dump() for row in rows],
        }
        raise HTTPException(status.HTTP_409_CONFLICT, detail=detail)
    db.commit()
    return ImportOut(applied=True, rows=rows)


@router.post(
    "/own-controls/{control_id}/versions",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Change an own control: add a version",
    description="The whole control as it should read. Names, descriptions, owners, frequencies "
    "and framework controls take effect at once. Changing its rule types or status record, or "
    "retiring it, needs a `justification` and, while review is required, someone else's "
    "approval. Refused while another version waits for review. Requires the `X-CSRF-Token` "
    "header.",
    responses={
        404: {"description": "No such control"},
        409: {"description": "A version is waiting, nothing changed, or it conflicts"},
    },
)
def revise_own_control(
    control_id: Annotated[int, Path(gt=0)],
    body: VersionIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> VersionOut:
    try:
        row = own.revise(db, control_id, body.draft(), _actor(principal))
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such control") from None
    except ChangeConflict as error:
        raise _conflict(error) from None
    return _committed(db, row)


@router.post(
    "/own-controls/versions/{version_id}/approve",
    response_model=VersionOut,
    summary="Approve a version waiting for review, which puts it in force",
    description="Someone other than the proposer, with `policy:write`. Requires the "
    "`X-CSRF-Token` header.",
    responses={
        403: {"description": "Missing permission, CSRF failure, or approving one's own change"},
        404: {"description": "No such version"},
        409: {"description": "Already decided, or it can no longer be made"},
    },
)
def approve_own_control(
    version_id: Annotated[int, Path(gt=0)],
    body: ApproveIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> VersionOut:
    try:
        row = own.approve(db, version_id, _actor(principal), body.note)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such version") from None
    except NotAllowed as error:
        raise _own_change(error) from None
    except ChangeConflict as error:
        raise _conflict(error) from None
    return _committed(db, row)


@router.post(
    "/own-controls/versions/{version_id}/reject",
    response_model=VersionOut,
    summary="Reject a version waiting for review, with a note",
    description="Someone other than the proposer, with `policy:write`. The version in force "
    "stays. Requires the `X-CSRF-Token` header.",
    responses={
        403: {"description": "Missing permission, CSRF failure, or rejecting one's own change"},
        404: {"description": "No such version"},
        409: {"description": "Already decided"},
    },
)
def reject_own_control(
    version_id: Annotated[int, Path(gt=0)],
    body: RejectIn,
    principal: Annotated[Principal, Depends(require(Permission.POLICY_WRITE))],
    db: Annotated[Session, Depends(database)],
) -> VersionOut:
    try:
        row = own.reject(db, version_id, _actor(principal), body.note)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such version") from None
    except NotAllowed as error:
        raise _own_change(error) from None
    except ChangeConflict as error:
        raise _conflict(error) from None
    return _committed(db, row)
