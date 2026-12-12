"""XLSX reference documents read straight from the workbook, visible sheets only.

Docling splits a sheet into separate tables at empty rows and columns, which tore Renstra
indicator names from their targets and ingested hidden working sheets; the workbook keeps
every row whole.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl

from app.services.ingestion_data_acuan.tables import clean, table_rows


def _value(cell: Any) -> str:
    value = cell.value
    if value is None or isinstance(value, bool):
        return "" if value is None else str(value)
    if isinstance(value, (int, float)):
        if "%" in (cell.number_format or ""):
            return f"{value * 100:g}%"
        return str(int(value)) if float(value).is_integer() else str(round(value, 6))
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    text = clean(value)
    return "" if text.startswith("#") and (text.endswith("!") or text == "#N/A") else text  # formula errors


def _sheet_tables(ws: Any) -> tuple[list[str], list[list[str]], list[list[str]]]:
    """Return (title lines, header rows, body rows) of one sheet."""
    rows = [[_value(c) for c in row] for row in ws.iter_rows()]
    width = max((len(r) for r in rows), default=0)
    # The header is the first row filling more than half the columns, extended down by the
    # vertical merges that start in it (Renstra: "TARGET" above "2025".."2029").
    start = next((i for i, r in enumerate(rows) if sum(bool(v) for v in r) * 2 > width), None)
    if start is None:
        start, end = 0, -1
    else:
        end = max([m.max_row - 1 for m in ws.merged_cells.ranges if m.min_row - 1 == start] + [start])
    for m in ws.merged_cells.ranges:
        anchor = rows[m.min_row - 1][m.min_col - 1]
        in_header = start <= m.min_row - 1 <= end
        for r in range(m.min_row - 1, m.max_row):
            # Header merges repeat in every column (labels); body merges only down the first column.
            for c in range(m.min_col - 1, m.max_col if in_header else m.min_col):
                rows[r][c] = anchor
    titles = list(dict.fromkeys(v for r in rows[:start] for v in r if v))
    return titles, rows[start:end + 1], rows[end + 1:]


def xlsx_chunks(path: str | Path) -> list[dict[str, Any]]:
    path = Path(path)
    workbook = openpyxl.load_workbook(path, data_only=True)  # cached formula results, not formulas
    chunks: list[dict[str, Any]] = []
    sheets = [ws for ws in workbook.worksheets if ws.sheet_state == "visible"]
    for sheet_no, ws in enumerate(sheets, start=1):  # dense numbering, like Docling's sheet pages
        titles, header, body = _sheet_tables(ws)
        for _, path_labels, text in table_rows(header, body):
            chunks.append({
                "text": text,
                "chunk_index": len(chunks),
                "page_numbers": [sheet_no],
                "headings": [ws.title, *titles, *path_labels],
                "filename": path.name,
                "metadata": {},
            })
    return chunks
