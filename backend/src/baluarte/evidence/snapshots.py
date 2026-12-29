"""Evidence snapshots (M27.5, ADR-0030): a project's settings exactly as the provider's API last
reported them, saved as a PDF on a draft file evidence item, with when and where each was read
and its digest (docs/EVIDENCE_MANAGEMENT.md#evidence-snapshots-m275).
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, Preformatted, SimpleDocTemplate, Spacer
from sqlalchemy.orm import Session

from baluarte.db.models import EvidenceCapture, EvidenceItem, GitLabInstance, GitLabProject
from baluarte.evidence import items
from baluarte.evidence.items import Actor, EvidenceRefused, Fields
from baluarte.evidence.observations import latest, verify
from baluarte.evidence.report import (
    BOTTOM,
    FONT,
    MUTED,
    PAGE,
    SIDE,
    TOP,
    _register_fonts,
    _styles,
    _table,
    text,
)
from baluarte.integrations.bitbucket import discovery as bitbucket_discovery
from baluarte.integrations.bitbucket import settings as bitbucket_settings
from baluarte.integrations.github import branches as github_branches
from baluarte.integrations.github import discovery as github_discovery
from baluarte.integrations.github import repositories as github_repositories
from baluarte.integrations.gitlab import (
    access,
    branches,
    labels,
    release_protections,
    security_policies,
)
from baluarte.integrations.gitlab.projects import PROJECT_SOURCES
from baluarte.sandbox import sandbox_mode
from baluarte.users import display_names

# Settings read for a project, in the order shown. Activity (changes, issues, time) is not a
# setting and is left out.
SETTINGS_SOURCES: tuple[str, ...] = (
    *PROJECT_SOURCES,
    *github_discovery.REPOSITORY_SOURCES,
    *bitbucket_discovery.REPOSITORY_SOURCES,
    branches.PROTECTION_SOURCE,
    github_branches.BRANCH_SOURCE,
    bitbucket_settings.BRANCH_SOURCE,
    access.APPROVALS_SOURCE,
    access.MEMBERS_SOURCE,
    access.ACCESS_TOKENS_SOURCE,
    access.TWO_FACTOR_SOURCE,
    security_policies.PROJECT_SOURCE,
    github_repositories.SECURITY_SOURCE,
    github_repositories.MEMBERS_SOURCE,
    bitbucket_settings.MEMBERS_SOURCE,
    release_protections.RELEASE_PROTECTION_SOURCE,
    labels.PROJECT_SOURCE,
    github_repositories.LABELS_SOURCE,
)
# Sources whose observations are compared with each other: a listing and a lookup of one record.
SOURCE_FAMILIES: tuple[tuple[str, ...], ...] = (
    tuple(PROJECT_SOURCES),
    github_discovery.REPOSITORY_SOURCES,
    bitbucket_discovery.REPOSITORY_SOURCES,
)
# Lines of one payload printed; the digest still covers all of it.
MAX_PAYLOAD_LINES = 2000
LINE_LENGTH = 110


@dataclass(frozen=True)
class Read:
    observation_id: int
    source: str
    source_ref: str | None
    collected_at: datetime
    status: str
    digest: str | None
    verified: bool
    payload: Any

    def summary(self) -> dict[str, Any]:
        return {
            "observation_id": self.observation_id,
            "source": self.source,
            "source_ref": self.source_ref,
            "collected_at": self.collected_at.isoformat(),
            "status": self.status,
            "payload_digest": self.digest,
        }


@dataclass(frozen=True)
class Snapshot:
    connection: str
    provider: str
    project: str
    taken_at: datetime
    taken_by: str
    reads: list[Read]


def reads(db: Session, project: GitLabProject) -> list[Read]:
    """The latest read of each setting, skipping failed reads while an older one exists."""
    found = []
    for source in dict.fromkeys(SETTINGS_SOURCES):
        row = latest(db, project.instance_id, "project_id", project.id, source, keep_last_good=True)
        if row is None:
            continue
        found.append(
            Read(
                observation_id=row.id,
                source=row.source,
                source_ref=row.source_ref,
                collected_at=row.collected_at,
                status=row.collection_status,
                digest=row.payload_digest,
                verified=verify(row),
                payload=row.payload if row.payload is not None else {"error": row.error},
            )
        )
    return found


def _payload_lines(payload: Any) -> tuple[str, bool]:
    lines = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False).splitlines()
    return "\n".join(lines[:MAX_PAYLOAD_LINES]), len(lines) > MAX_PAYLOAD_LINES


def _utc(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def render(snapshot: Snapshot) -> bytes:
    """The snapshot as PDF bytes; the same snapshot always gives the same bytes."""
    _register_fonts()
    styles = _styles()
    code = ParagraphStyle("code", parent=styles.cell, fontName=FONT, fontSize=6.5, leading=8)
    story: list[Flowable] = [
        Paragraph(text(f"Settings snapshot: {snapshot.project}"), styles.title),
        Spacer(1, 6),
        Paragraph(
            text(
                f"{snapshot.provider} connection {snapshot.connection}. Taken "
                f"{_utc(snapshot.taken_at)} by {snapshot.taken_by}."
            ),
            styles.body,
        ),
        Paragraph(
            text(
                "Each section shows a setting exactly as the provider's API reported it when "
                "Baluarte last read it, with the SHA-256 digest of what was read. Baluarte did "
                "not change or reinterpret it."
            ),
            styles.small,
        ),
    ]
    if sandbox_mode():
        story.append(Paragraph(text("SANDBOX: fictional data, not evidence."), styles.h2))
    story += [
        Paragraph("Settings read", styles.h1),
        _table(
            styles,
            ("Setting", "Read at", "Status", "SHA-256 of what was read"),
            [
                (
                    read.source,
                    _utc(read.collected_at),
                    read.status if read.verified else f"{read.status}; digest does not match",
                    read.digest or "",
                )
                for read in snapshot.reads
            ],
            (5, 2.4, 1.6, 4),
        ),
    ]
    for read in snapshot.reads:
        body, cut = _payload_lines(read.payload)
        story += [
            Paragraph(text(read.source), styles.h2),
            Paragraph(
                text(
                    f"{read.source_ref or ''} read {_utc(read.collected_at)}, {read.status}"
                    + (f", SHA-256 {read.digest}" if read.digest else "")
                ),
                styles.small,
            ),
            Preformatted(body, code, maxLineLength=LINE_LENGTH, newLineChars="  "),
        ]
        if cut:
            story.append(
                Paragraph(
                    text(f"Only the first {MAX_PAYLOAD_LINES} lines are printed."), styles.small
                )
            )
    footer = f"Baluarte settings snapshot: {snapshot.project}, taken {_utc(snapshot.taken_at)}"

    def draw(canvas: Canvas, _document: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 7.5)
        canvas.drawString(SIDE, 11 * mm, footer)
        canvas.drawRightString(PAGE[0] - SIDE, 11 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    buffer = io.BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=PAGE,
        leftMargin=SIDE,
        rightMargin=SIDE,
        topMargin=TOP,
        bottomMargin=BOTTOM,
        invariant=1,
        title=f"Baluarte settings snapshot: {snapshot.project}",
        author="Baluarte",
        lang="en",
    ).build(story, onFirstPage=draw, onLaterPages=draw)
    return buffer.getvalue()


def take(
    db: Session, project: GitLabProject, fields: Fields, by: Actor, now: datetime | None = None
) -> EvidenceItem:
    """A draft file evidence item holding a snapshot of the project's settings."""
    found = reads(db, project)
    if not found:
        raise EvidenceRefused(
            "nothing_read", "Nothing has been read for this project yet", invalid=True
        )
    instance = db.get(GitLabInstance, project.instance_id)
    if instance is None:
        raise EvidenceRefused("nothing_read", "The project's connection is gone", invalid=True)
    taken_at = now or datetime.now(UTC)
    pdf = render(
        Snapshot(
            connection=instance.name or instance.base_url,
            provider={"github": "GitHub", "bitbucket": "Bitbucket"}.get(
                instance.provider, "GitLab"
            ),
            project=project.path_with_namespace,
            taken_at=taken_at,
            taken_by=display_names(db, [by.user_id]).get(by.user_id) or by.actor,
            reads=found,
        )
    )
    item = items.create(db, "file", fields, by)
    stamp = taken_at.astimezone(UTC).strftime("%Y%m%d-%H%M")
    name = project.path_with_namespace.replace("/", "-")
    items.attach(db, item, pdf, f"snapshot-{name}-{stamp}.pdf", by)
    db.add(
        EvidenceCapture(
            evidence_item_id=item.id,
            method="snapshot",
            subject=project.path_with_namespace,
            project_id=project.id,
            sources=[read.summary() for read in found],
            captured_at=taken_at,
        )
    )
    db.flush()
    return item
