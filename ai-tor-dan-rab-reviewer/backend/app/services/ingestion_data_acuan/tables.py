"""Table rows as chunks: one data row per chunk, prefixed by the section rows above it.

Docling's chunker cut tables by token count, so chunks started mid-row and lost the rows
that give them meaning (Program > Kegiatan > Sasaran in Renstra, 11 > 11.1 in SBM).
"""
from __future__ import annotations

import re
from typing import Any, Iterator

_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?(?:\s|$)")
_LEVEL_WORDS = {"PROGRAM": 1, "KEGIATAN": 2}
_UNKNOWN_LEVEL = 10  # unnumbered section rows (e.g. "SP 1 ...") only replace each other
# "(1) (2) (3)": the row numbering the columns under the header; merged cells hold several numbers.
_COLUMN_NUMBER = re.compile(r"^\(\d+\)(\s*\(\d+\))*$")
_TRAILING_NUMBER = re.compile(r"(\s*\(\d+\))+$")  # "KABUPATEN/KOTA TUJUAN (2)": the number merged into the name


def clean(value: Any) -> str:
    return " ".join(str(value if value is not None else "").split())


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))  # merged cells repeat their text


def column_labels(header: list[list[str]], width: int) -> list[str]:
    """One label per column, joining multi-row headers top-down ("TARGET" + "2025")."""
    return [" ".join(_unique([clean(row[c]) if c < len(row) else "" for row in header])) for c in range(width)]


def _level(first_cell: str) -> int:
    number = _NUMBER.match(first_cell)
    if number:
        return number.group(1).count(".") + 1
    return _LEVEL_WORDS.get(first_cell.split()[0].upper().rstrip(":"), _UNKNOWN_LEVEL)


def numbers_only(row: list[str]) -> bool:
    filled = [c for c in row if c]
    return bool(filled) and all(_COLUMN_NUMBER.match(c) for c in filled)


def _prepare(header: list[list[str]], body: list[list[str]]):
    """Clean the grid; return (header, body, titles, width).

    Columns empty everywhere (layout gaps, OCR artefacts) are dropped so they do not count when
    spotting section rows, and so are the column numbers in the header. A header row with one value
    across every column is the table's title (SBM: "SATUAN BIAYA TRANSPORTASI DARAT ..."): it goes
    to the section path instead of being glued to every column label.
    """
    width = max([len(r) for r in header + body] or [0])
    pad = lambda row: [clean(c) for c in row] + [""] * (width - len(row))  # noqa: E731
    header, body = [pad(r) for r in header], [pad(r) for r in body]
    used = [c for c in range(width) if any(row[c] for row in header + body)]
    header = [[_TRAILING_NUMBER.sub("", row[c]) for c in used] for row in header if not numbers_only(row)]
    body = [[row[c] for c in used] for row in body]  # numbering rows are skipped later, keeping row indexes
    width = len(used)
    is_title = lambda row: width > 1 and row[0] and all(c == row[0] for c in row)  # noqa: E731
    titles = [row[0] for row in header if is_title(row)]
    return [row for row in header if not is_title(row)], body, titles, width


def header_key(header: list[list[str]]) -> tuple[str, ...]:
    """The column labels, to recognise a table repeating the previous table's header on a new page."""
    header, _, _, width = _prepare(header, [])
    return tuple(_unique(column_labels(header, width)))


def _row_text(cells: list[str], labels: list[str]) -> str:
    pairs: list[list[str]] = []
    for label, value in zip(labels, cells):
        if not value:
            continue
        if pairs and label and pairs[-1][0] == label:  # one header spanning several columns (e.g. NO/URAIAN)
            pairs[-1][1] += " " + value
        else:
            pairs.append([label, value])
    return "; ".join(f"{label}: {value}" if label else value for label, value in pairs)


def table_rows(header: list[list[str]], body: list[list[str]],
               stack: list[tuple[int, str]] | None = None) -> Iterator[tuple[int, list[str], str]]:
    """Yield (body row index, section path, row text) for every data row.

    Grid convention: header cells spanning columns repeat their text in each column; body cells
    spanning columns keep it in the first column only, so equal neighbouring values are real.

    A row filling at most half of the columns is a section row: it opens a level in the path
    instead of becoming a chunk. Neighbouring columns under one header label count as one column,
    so a NO/URAIAN header that TableFormer split into six columns does not turn data into sections. Its level comes from its number depth (11.1 -> 2) or keyword
    (Program, Kegiatan). A data row with an empty first column (a Renstra output under its
    indicator) also carries the last data row that had one.

    `stack` is the section path as (level, text); pass the previous table's list to continue its
    path (a table split over pages).
    """
    header, body, titles, width = _prepare(header, body)
    labels = column_labels(header, width)
    starts = [c for c in range(width) if c == 0 or not labels[c] or labels[c] != labels[c - 1]]
    spans = list(zip(starts, starts[1:] + [width]))
    stack = [] if stack is None else stack
    if titles and [text for level, text in stack if level == 0] != titles:
        stack[:] = [(0, title) for title in titles]  # level 0: section rows never pop the title
    parent: str | None = None
    for index, cells in enumerate(body):
        filled = [c for c in cells if c]
        if not filled or numbers_only(cells):
            continue
        if sum(any(cells[a:b]) for a, b in spans) * 2 <= len(spans):
            section = (_level(filled[0]), " ".join(_unique(filled)))
            if section in stack:
                continue  # repeated at the top of the next page: keep the deeper levels under it
            while stack and stack[-1][0] >= section[0]:
                stack.pop()
            stack.append(section)
            parent = None
            continue
        path = [label for _, label in stack]
        if cells[0]:
            parent = " ".join(_unique(cells)[:3])
        elif parent:
            path.append(parent)
        yield index, path, _row_text(cells, labels)
