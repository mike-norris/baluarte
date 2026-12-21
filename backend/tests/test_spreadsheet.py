"""Reading uploaded spreadsheets of controls (M27.3): CSV and .xlsx, first sheet only."""

import io
import zipfile
from datetime import date

import pytest
import xlsxwriter

from baluarte.spreadsheet import MAX_BYTES, MAX_ROWS, Unreadable, read_table


def workbook(*sheets: list[list[object]]) -> bytes:
    sink = io.BytesIO()
    book = xlsxwriter.Workbook(sink, {"in_memory": True})
    dated = book.add_format({"num_format": "dd/mm/yyyy"})
    for rows in sheets:
        sheet = book.add_worksheet()
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if isinstance(value, date):
                    sheet.write_datetime(r, c, value, dated)
                elif value is not None:
                    sheet.write(r, c, value)
    book.close()
    return sink.getvalue()


def test_a_csv_is_read_with_its_delimiter_and_without_a_byte_order_mark() -> None:
    content = "﻿ID;Name;Owner\nAC-01; Visible code ;\n\n;;\nAC-02;Reviews;Lead\n"

    assert read_table(content.encode(), "controls.csv") == [
        ["ID", "Name", "Owner"],
        ["AC-01", "Visible code"],
        ["AC-02", "Reviews", "Lead"],
    ]


def test_a_csv_that_is_not_utf8_is_still_read() -> None:
    assert read_table("ID,Name\nAC-01,Café\n".encode("cp1252"), "c.csv")[1] == ["AC-01", "Café"]


def test_the_first_sheet_of_a_workbook_is_read_with_dates_numbers_and_gaps() -> None:
    content = workbook(
        [
            ["ID", "Name", "Review by", "Count", "Retired"],
            ["AC-01", "Visible code", date(2027, 6, 30), 3, False],
            ["AC-02", None, None, 2.5],
        ],
        [["Other sheet"]],
    )

    assert read_table(content, "controls.xlsx") == [
        ["ID", "Name", "Review by", "Count", "Retired"],
        ["AC-01", "Visible code", "2027-06-30", "3", "FALSE"],
        ["AC-02", "", "", "2.5"],
    ]


def test_a_workbook_part_with_a_document_type_is_refused() -> None:
    sink = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(workbook([["ID"]]))) as source,
        zipfile.ZipFile(sink, "w") as target,
    ):
        for item in source.infolist():
            data = source.read(item)
            if item.filename == "xl/workbook.xml":
                data = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>' + data[38:]
            target.writestr(item, data)

    with pytest.raises(Unreadable, match="could not be read"):
        read_table(sink.getvalue(), "controls.xlsx")


@pytest.mark.parametrize(
    ("content", "filename", "message"),
    [
        (b"", "c.csv", "empty"),
        (b"x" * (MAX_BYTES + 1), "c.csv", "2 MiB"),
        (b"\xd0\xcf\x11\xe0old", "c.xls", "Save the spreadsheet"),
        (b"PK\x03\x04broken", "c.xlsx", "not an Excel workbook"),
        (b"\x00\x01binary", "c.bin", "not a CSV"),
        (("ID\n" + "x\n" * (MAX_ROWS + 1)).encode(), "c.csv", "at most"),
    ],
)
def test_files_that_cannot_be_read_say_why(content: bytes, filename: str, message: str) -> None:
    with pytest.raises(Unreadable, match=message):
        read_table(content, filename)
