"""Read the first sheet of an uploaded CSV or Excel (.xlsx) file as rows of text.

Only the standard library: .xlsx is a zip of XML parts. Parts with a document type declaration
are refused (a workbook never has one), and every part read is size-limited, so neither entity
expansion nor a zip bomb gets through. Numbers formatted as dates come back as ISO dates.
"""

import csv
import io
import posixpath
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree

MAX_BYTES = 2 * 1024 * 1024
MAX_PART_BYTES = 20 * 1024 * 1024
MAX_ROWS = 1000
MAX_COLUMNS = 30
MAX_CELL = 4000

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PACKAGE_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_BUILT_IN_DATES = {*range(14, 23), *range(27, 37), *range(45, 48), *range(50, 59)}
_EXCEL_EPOCH = date(1899, 12, 30)


class Unreadable(ValueError):
    """The file is not a CSV or .xlsx file this can read."""


def read_table(content: bytes, filename: str) -> list[list[str]]:
    """Rows of the first sheet, trailing empty cells and empty rows dropped."""
    if not content:
        raise Unreadable("The file is empty.")
    if len(content) > MAX_BYTES:
        raise Unreadable("A spreadsheet is at most 2 MiB.")
    if content[:4] == b"PK\x03\x04":
        rows = _xlsx(content)
    elif filename.lower().endswith((".xlsx", ".xlsm", ".xls")):
        raise Unreadable("Save the spreadsheet as .xlsx or CSV.")
    else:
        rows = _csv(content)
    table = [_trimmed(row) for row in rows]
    table = [row for row in table if row]
    if len(table) > MAX_ROWS + 1:
        raise Unreadable(f"A spreadsheet has at most {MAX_ROWS} rows below its headings.")
    return table


def _trimmed(row: list[str]) -> list[str]:
    cells = [cell.strip()[:MAX_CELL] for cell in row[:MAX_COLUMNS]]
    while cells and not cells[-1]:
        cells.pop()
    return cells


def _csv(content: bytes) -> list[list[str]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise Unreadable("The file is not a CSV or .xlsx spreadsheet.")
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:8192], ",;\t")
    except csv.Error:
        dialect = csv.excel
    try:
        return list(csv.reader(io.StringIO(text), dialect))
    except csv.Error as error:
        raise Unreadable(f"The CSV file could not be read: {error}.") from None


def _part(archive: zipfile.ZipFile, name: str) -> ElementTree.Element | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_PART_BYTES:
        raise Unreadable("The spreadsheet is too large.")
    with archive.open(info) as handle:
        data = handle.read(MAX_PART_BYTES + 1)
    if len(data) > MAX_PART_BYTES:
        raise Unreadable("The spreadsheet is too large.")
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise Unreadable("The spreadsheet could not be read.")
    try:
        return ElementTree.fromstring(data)  # noqa: S314 -- DTDs and entities refused above
    except ElementTree.ParseError:
        raise Unreadable("The spreadsheet could not be read.") from None


def _first_sheet(archive: zipfile.ZipFile) -> str:
    workbook = _part(archive, "xl/workbook.xml")
    rels = _part(archive, "xl/_rels/workbook.xml.rels")
    if workbook is None or rels is None:
        raise Unreadable("The file is not an Excel workbook.")
    sheet = workbook.find(f"{_MAIN}sheets/{_MAIN}sheet")
    if sheet is None:
        raise Unreadable("The workbook has no sheets.")
    rel_id = sheet.get(f"{_REL}id")
    for rel in rels.iter(f"{_PACKAGE_REL}Relationship"):
        if rel.get("Id") == rel_id:
            target = rel.get("Target", "")
            if target.startswith("/"):
                return target.lstrip("/")
            return posixpath.normpath(posixpath.join("xl", target))
    raise Unreadable("The workbook's first sheet is missing.")


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    root = _part(archive, "xl/sharedStrings.xml")
    if root is None:
        return []
    return ["".join(t.text or "" for t in item.iter(f"{_MAIN}t")) for item in root]


def _date_styles(archive: zipfile.ZipFile) -> set[int]:
    """Indexes of cell styles whose number format shows a date."""
    root = _part(archive, "xl/styles.xml")
    if root is None:
        return set()
    custom = {
        int(fmt.get("numFmtId", "0"))
        for fmt in root.iter(f"{_MAIN}numFmt")
        if re.search(r"[dmy]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", fmt.get("formatCode", "")))
    }
    xfs = root.find(f"{_MAIN}cellXfs")
    if xfs is None:
        return set()
    return {
        index
        for index, xf in enumerate(xfs)
        if int(xf.get("numFmtId", "0")) in _BUILT_IN_DATES | custom
    }


def _column(reference: str) -> int:
    number = 0
    for letter in reference:
        if not letter.isalpha():
            break
        number = number * 26 + ord(letter.upper()) - 64
    return number - 1


def _value(cell: ElementTree.Element, strings: list[str], dates: set[int]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(f"{_MAIN}t"))
    raw = cell.findtext(f"{_MAIN}v") or ""
    if kind == "s":
        index = int(raw) if raw.isdigit() else -1
        return strings[index] if 0 <= index < len(strings) else ""
    if kind == "b":
        return "TRUE" if raw == "1" else "FALSE"
    if kind == "n" and raw:
        try:
            number = float(raw)
        except ValueError:
            return raw
        if int(cell.get("s", "0")) in dates and 0 < number < 2958466:
            return (_EXCEL_EPOCH + timedelta(days=int(number))).isoformat()
        return str(int(number)) if number.is_integer() else raw
    return raw


def _xlsx(content: bytes) -> list[list[str]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        raise Unreadable("The file is not an Excel workbook.") from None
    with archive:
        sheet = _part(archive, _first_sheet(archive))
        if sheet is None:
            raise Unreadable("The workbook's first sheet is missing.")
        strings = _shared_strings(archive)
        dates = _date_styles(archive)
        rows: list[list[str]] = []
        for row in sheet.iter(f"{_MAIN}row"):
            cells: list[str] = []
            for position, cell in enumerate(row.iter(f"{_MAIN}c")):
                reference = cell.get("r")
                index = _column(reference) if reference else position
                if index >= MAX_COLUMNS:
                    continue
                cells.extend([""] * (index + 1 - len(cells)))
                cells[index] = _value(cell, strings, dates)
            rows.append(cells)
            if len(rows) > MAX_ROWS + 1:
                raise Unreadable(f"A spreadsheet has at most {MAX_ROWS} rows below its headings.")
        return rows
