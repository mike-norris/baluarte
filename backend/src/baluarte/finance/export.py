"""Finance export (docs/LABOR_COST.md#reconciliation-and-exports-m175).

A month's cost lines and both reconciliation views as a zip of CSV and JSON Lines, with a
manifest and SHA-256 digests in the style of the evidence exports. Every line carries the ids of
its timesheet line and version, rate, exchange rate, classification and policy version, and
``approvals`` lists the timesheet decisions behind the lines, so each figure traces back to its
records. It holds pay, so it is never part of an audit-period evidence package.
"""

import csv
import hashlib
import io
import json
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from baluarte import __version__
from baluarte.db.models import TimesheetDecision
from baluarte.finance.reconcile import Group, Reconciliation
from baluarte.sandbox import manifest_mark

EXPORT_FORMAT = "finance-export/v1"
MANIFEST_FORMAT = "finance-manifest/v1"

LINE_COLUMNS = [
    "line_key", "frozen_line_id", "timesheet_line_id", "timesheet_id", "timesheet_version",
    "line_digest", "person_id", "work_date", "minutes", "hours", "category", "reference",
    "work_group", "state", "reason", "rate_id", "hourly_amount", "rate_currency",
    "loaded_factor", "amount", "exchange_rate_id", "exchange_rate", "reporting_amount",
    "treatment", "capex_percent", "classified_by", "classification_id", "policy_version_id",
    "label_map_version_id", "phase", "capex", "opex",
]  # fmt: skip
GROUP_COLUMNS = [
    "key", "label", "lines", "hours", "amount", "capex", "opex", "provisional", "unpriced_hours",
]  # fmt: skip
ADJUSTMENT_COLUMNS = [
    "id", "close_id", "line_key", "kind", "person_id", "work_date", "reference", "category",
    "previous_line_id", "timesheet_line_id", "timesheet_version", "previous_state", "state",
    "hours_delta", "amount_delta", "capex_delta", "opex_delta", "provisional_delta",
]  # fmt: skip
APPROVAL_COLUMNS = [
    "timesheet_id",
    "action",
    "actor",
    "user_id",
    "acting_as",
    "digest",
    "decided_at",
]

CONTENTS = [
    "README.txt            this summary",
    "lines.csv/.jsonl      each cost line with the ids of the records it came from",
    "by_person.csv         totals per person",
    "by_work.csv           totals per project and epic (or category without a project)",
    "adjustments.csv/.jsonl  changes to the month posted by later closes",
    "approvals.csv         the decisions on each timesheet the lines come from",
    "manifest.json         each file's SHA-256, bytes and rows, totals and the difference",
    "SHA256SUMS            sha256sum -c SHA256SUMS checks every file",
]


def _text(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _csv(columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(columns), extrasaction="raise")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _text(row.get(k)) for k in columns})
    return buffer.getvalue().encode()


def _jsonl(columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> bytes:
    out = [
        json.dumps(
            {k: None if row.get(k) is None else _text(row.get(k)) for k in columns},
            ensure_ascii=False,
        )
        for row in rows
    ]
    return ("\n".join(out) + "\n").encode() if out else b""


def _groups(groups: Sequence[Group]) -> list[dict[str, Any]]:
    return [{"key": g.key, "label": g.label, **g.sums.json()} for g in groups]


def build(
    db: Session, rec: Reconciliation, requested_by: str, now: datetime
) -> tuple[bytes, str, dict[str, Any]]:
    """The zip, its file name and its manifest."""
    work_of = {key: g.label for g in rec.by_work for key in g.line_keys}
    lines = [{**row, "work_group": work_of.get(row["line_key"], "")} for row in rec.lines]
    sheet_ids = sorted({row["timesheet_id"] for row in rec.lines})
    approvals = [
        {c: getattr(d, c) for c in APPROVAL_COLUMNS}
        for d in (
            db.scalars(
                select(TimesheetDecision)
                .where(TimesheetDecision.timesheet_id.in_(sheet_ids))
                .order_by(TimesheetDecision.timesheet_id, TimesheetDecision.id)
            ).all()
            if sheet_ids
            else []
        )
    ]
    month = f"{rec.month:%Y-%m}"
    difference = {k: str(v) for k, v in rec.difference.items()}
    figures = "as closed" if rec.source == "closed" else "calculated now; the month is not closed"
    readme = "\n".join(
        [
            "Baluarte finance export",
            "",
            f"Month:               {month}",
            f"Figures:             {figures}",
            f"Reporting currency:  {rec.reporting_currency or 'none set'}",
            f"Generated at:        {now.isoformat()}",
            f"Lines:               {len(lines)}",
            f"Total:               {rec.total.amount} (CapEx {rec.total.capex}, "
            f"OpEx {rec.total.opex}, provisional {rec.total.provisional})",
            f"Unpriced hours:      {rec.total.unpriced_hours}",
            f"Adjustments posted:  {len(rec.adjustments)}",
            f"Not approved:        {len(rec.outstanding)} timesheet periods (left out)",
            "",
            "By person and by project and epic sum the same lines; manifest.json gives the",
            "difference between them, which is zero.",
            "",
            "This export contains pay. Keep it with finance records, not audit evidence.",
            "",
            "Contents",
            *[f"  {line}" for line in CONTENTS],
            "",
        ]
    ).encode()
    files = {
        "README.txt": readme,
        "lines.csv": _csv(LINE_COLUMNS, lines),
        "lines.jsonl": _jsonl(LINE_COLUMNS, lines),
        "by_person.csv": _csv(GROUP_COLUMNS, _groups(rec.by_person)),
        "by_work.csv": _csv(GROUP_COLUMNS, _groups(rec.by_work)),
        "adjustments.csv": _csv(ADJUSTMENT_COLUMNS, rec.adjustments),
        "adjustments.jsonl": _jsonl(ADJUSTMENT_COLUMNS, rec.adjustments),
        "approvals.csv": _csv(APPROVAL_COLUMNS, approvals),
    }
    sink = io.BytesIO()
    entries = []
    sums = []
    with zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
            digest = hashlib.sha256(data).hexdigest()
            rows = 0
            if name.endswith(".csv"):
                rows = max(len(list(csv.reader(io.StringIO(data.decode(), newline="")))) - 1, 0)
            elif name.endswith(".jsonl"):
                rows = sum(1 for line in data.splitlines() if line.strip())
            entries.append({"name": name, "sha256": digest, "bytes": len(data), "rows": rows})
            sums.append(f"{digest}  {name}")
        manifest = {
            "manifest_format": MANIFEST_FORMAT,
            "export_format": EXPORT_FORMAT,
            **manifest_mark(),
            "export_id": str(uuid4()),
            "generated_at": now.isoformat(),
            "baluarte_version": __version__,
            "month": month,
            "source": rec.source,
            "close_id": rec.close_id,
            "reporting_currency": rec.reporting_currency,
            "requested_by": requested_by,
            "totals": {k: str(v) for k, v in rec.total.json().items()},
            "difference": difference,
            "counts": {
                "lines": len(lines),
                "adjustments": len(rec.adjustments),
                "approvals": len(approvals),
                "outstanding": len(rec.outstanding),
                "missing": len(rec.missing),
            },
            "files": entries,
        }
        manifest_bytes = json.dumps(manifest, indent=2, ensure_ascii=False).encode()
        archive.writestr("manifest.json", manifest_bytes)
        sums.append(f"{hashlib.sha256(manifest_bytes).hexdigest()}  manifest.json")
        archive.writestr("SHA256SUMS", ("\n".join(sums) + "\n").encode())
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    return sink.getvalue(), f"baluarte-finance-{month}-{stamp}.zip", manifest
