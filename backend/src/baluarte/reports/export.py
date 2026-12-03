"""Report exports (roadmap M19.3): a report as a zip of CSV files, or of an .xlsx workbook, with
its definition, a manifest and SHA-256 digests in the style of the finance and evidence exports.

Both formats hold the same figures: the groups and total, the coverage, and every line behind
the total as far as the reader may see it (people and amounts for finance only). Numbers and
dates are typed in the workbook; CSV writes decimals exactly. Withheld money stays withheld.
"""

import csv
import hashlib
import io
import json
import zipfile
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

import xlsxwriter

from baluarte import __version__
from baluarte.reports.engine import Result
from baluarte.reports.facts import Read
from baluarte.sandbox import manifest_mark

Format = Literal["csv", "xlsx"]
EXPORT_FORMAT = "report-export/v1"
MANIFEST_FORMAT = "report-manifest/v1"
LINE_FIRST = ["line_key", "timesheet_line_id", "work_date", "person_id", "person", "hours"]


def _plain(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def summary_rows(result: Result) -> tuple[list[str], list[dict[str, Any]]]:
    """One row per group and one for the total; withheld money is empty, flagged ``withheld``."""
    measures = [m for m in result.definition.measures]
    money = {m.key for m in measures if m.money}
    columns = [*result.group_by, *(m.key for m in measures), "withheld"]

    def row(keys: Mapping[str, str], cell: Any) -> dict[str, Any]:
        out: dict[str, Any] = dict(keys)
        for m in measures:
            if m.key == "people":
                out[m.key] = Decimal(len(cell.people))
            elif cell.withheld and m.key in money:
                out[m.key] = None
            else:
                out[m.key] = cell.measures.get(m.key, Decimal(0))
        out["withheld"] = cell.withheld
        return out

    rows = [row({d: v[1] for d, v in g.keys}, g.cell) for g in result.groups]
    total = dict.fromkeys(result.group_by, "Total")
    rows.append(row(total, result.total))
    return columns, rows


def line_rows(lines: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    """The lines flattened: their own fields, then their detail, then how each was priced."""
    columns = list(LINE_FIRST)
    rows = []
    for line in lines:
        flat: dict[str, Any] = {k: line.get(k) for k in LINE_FIRST}
        for section in ("detail", "money"):
            for key, value in (line.get(section) or {}).items():
                name = key if section == "detail" else f"money_{key}"
                if name not in columns:
                    columns.append(name)
                flat[name] = value
        rows.append(flat)
    return columns, rows


def coverage_rows(read: Read) -> tuple[list[str], list[dict[str, Any]]]:
    columns = ["month", "source", "lines", "submitted", "unpriced_lines"]
    return columns, [{c: getattr(x, c) for c in columns} for x in read.coverage]


def definition_of(result: Result) -> dict[str, Any]:
    d = result.definition
    return {
        "key": d.key,
        "title": d.title,
        "description": d.description,
        "measures": [
            {"key": m.key, "label": m.label, "unit": m.unit, "formula": m.formula}
            for m in d.measures
        ],
        "dimensions": [
            {"key": x.key, "label": x.label, "description": x.description} for x in d.dimensions
        ],
        "sources": list(d.sources),
        "limitations": list(d.limitations),
    }


def _csv(columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=list(columns), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _plain(row.get(k)) for k in columns})
    return buffer.getvalue().encode()


def _xlsx(sheets: Sequence[tuple[str, Sequence[str], Sequence[Mapping[str, Any]]]]) -> bytes:
    buffer = io.BytesIO()
    book = xlsxwriter.Workbook(
        buffer, {"in_memory": True, "strings_to_numbers": False, "strings_to_formulas": False}
    )
    book.set_properties({"title": "Baluarte report", "created": datetime(2000, 1, 1)})
    bold = book.add_format({"bold": True})
    dated = book.add_format({"num_format": "yyyy-mm-dd"})
    number = book.add_format({"num_format": "0.00##"})
    for name, columns, rows in sheets:
        sheet = book.add_worksheet(name)
        for col, title in enumerate(columns):
            sheet.write_string(0, col, title, bold)
        for r, row in enumerate(rows, start=1):
            for col, key in enumerate(columns):
                value = row.get(key)
                if value is None:
                    continue
                if isinstance(value, bool):
                    sheet.write_boolean(r, col, value)
                elif isinstance(value, (Decimal, int, float)):
                    sheet.write_number(r, col, float(value), number)
                elif isinstance(value, datetime):
                    sheet.write_datetime(r, col, value.replace(tzinfo=None), dated)
                elif isinstance(value, date):
                    sheet.write_datetime(
                        r, col, datetime(value.year, value.month, value.day), dated
                    )
                else:
                    sheet.write_string(r, col, str(value))
        sheet.freeze_panes(1, 0)
    book.close()
    return buffer.getvalue()


def build(
    result: Result,
    read: Read,
    lines: Sequence[Mapping[str, Any]],
    fmt: Format,
    *,
    since: date,
    until: date,
    requested_by: str,
    now: datetime,
) -> tuple[bytes, str, dict[str, Any]]:
    """The zip, its file name and its manifest."""
    summary = summary_rows(result)
    detail = line_rows(lines)
    coverage = coverage_rows(read)
    definition = definition_of(result)
    files: dict[str, tuple[bytes, int | None]] = {}
    if fmt == "csv":
        files["summary.csv"] = (_csv(*summary), len(summary[1]))
        files["lines.csv"] = (_csv(*detail), len(detail[1]))
        files["coverage.csv"] = (_csv(*coverage), len(coverage[1]))
    else:
        definition_sheet = (
            ["part", "key", "text"],
            [
                *(
                    {"part": "measure", "key": m["key"], "text": m["formula"]}
                    for m in definition["measures"]
                ),
                *({"part": "source", "key": "", "text": s} for s in definition["sources"]),
                *({"part": "limitation", "key": "", "text": s} for s in definition["limitations"]),
            ],
        )
        files["report.xlsx"] = (
            _xlsx(
                [
                    ("Summary", *summary),
                    ("Lines", *detail),
                    ("Coverage", *coverage),
                    ("Definition", *definition_sheet),
                ]
            ),
            None,
        )
    files["definition.json"] = (json.dumps(definition, indent=2).encode(), None)
    total = summary[1][-1]
    files["README.txt"] = (
        "\n".join(
            [
                "Baluarte report export",
                "",
                f"Report:      {result.definition.title}",
                f"Months:      {since:%Y-%m} to {until:%Y-%m}",
                f"Grouped by:  {', '.join(result.group_by) or 'nothing'}",
                f"Filters:     {json.dumps(result.filters) if result.filters else 'none'}",
                f"Currency:    {read.currency or 'none'}",
                f"Generated:   {now.isoformat()}",
                f"Lines:       {len(lines)}",
                "",
                "The summary's groups and total sum the lines listed; definition.json gives each",
                "measure's formula, the sources and the known limitations. Withheld money is left",
                "empty. sha256sum -c SHA256SUMS checks every file.",
                "",
            ]
        ).encode(),
        None,
    )
    manifest = {
        "format": MANIFEST_FORMAT,
        "export_format": EXPORT_FORMAT,
        **manifest_mark(),
        "baluarte_version": __version__,
        "report": result.definition.key,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "group_by": result.group_by,
        "filters": result.filters,
        "currency": read.currency,
        "generated_at": now.isoformat(),
        "requested_by": requested_by,
        "total": {k: _plain(v) if v is not None else None for k, v in total.items()},
        "files": [
            {
                "name": name,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                **({"rows": rows} if rows is not None else {}),
            }
            for name, (data, rows) in files.items()
        ],
    }
    manifest_bytes = json.dumps(manifest, indent=2).encode()
    sums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in [
            *((n, d) for n, (d, _) in files.items()),
            ("manifest.json", manifest_bytes),
        ]
    ).encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, (data, _) in files.items():
            archive.writestr(name, data)
        archive.writestr("manifest.json", manifest_bytes)
        archive.writestr("SHA256SUMS", sums)
    filename = f"baluarte-{result.definition.key}-{since:%Y-%m}-{until:%Y-%m}-{fmt}.zip"
    return buffer.getvalue(), filename, manifest
