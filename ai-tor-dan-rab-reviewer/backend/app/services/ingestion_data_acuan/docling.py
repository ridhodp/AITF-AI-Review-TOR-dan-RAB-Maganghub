"""Chunk reference documents: PDF/DOCX converted by Doclingo, XLSX read from the workbook."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from docling.chunking import HybridChunker
from docling_core.types.doc import (DocItemLabel, DoclingDocument, GroupItem, ListItem, SectionHeaderItem, TableItem, TextItem,
                                    TitleItem)

from app.core.config import settings
from app.services.ingestion_data_acuan.categories import TABLE_ROWS_NOT_EMBEDDED
from app.services.ingestion_data_acuan.doclingo import convert_document
from app.services.ingestion_data_acuan.tables import header_key, numbers_only, table_rows
from app.services.ingestion_data_acuan.xlsx import xlsx_chunks

logger = logging.getLogger(__name__)

# "1." or "9.4.4" opening a row TableFormer marked as header: it is a data row (SBM numbering).
_DATA_NUMBER = re.compile(r"^\d+(\.\d+)*\.$|^\d+(\.\d+)+$")
_HEADER_SEARCH_ROWS = 4  # title or section row + up to two header rows + the column numbers
# A section heading numbered "6.", "1.2.1" or lettered "C.": its number, then its title.
_HEADING_NUMBER = re.compile(r"^(\d+(?:\.\d+)*|[A-Z])\.?\s+\S")
_LIST_MARKER = re.compile(r"^(\d+(?:\.\d+)*|[A-Z])\.?$")
_MAX_HEADING_WORDS = 8
# A regulation heading standing alone on its line: "Pasal 1", "Pasal 118A", "Pasal II", "BAB IV", "Bagian Kesatu".
_LAW_HEADING = re.compile(r"(Pasal) (?:\d+[A-Z]?|[IVXLC]+)|(BAB) [IVXLC]+[A-Z]?|(Bagian) Ke\w+|(Paragraf) \d+")
_FILL_IN = re.compile(r"\.{3}|…")  # dots to fill in on a form ("1. ………… (27)"), not a title

_CHUNKER: HybridChunker | None = None


def get_chunker() -> HybridChunker:
    """Narrative-text chunker, built once (it loads the embedding model's tokenizer)."""
    global _CHUNKER
    if _CHUNKER is None:
        _CHUNKER = HybridChunker(tokenizer=settings.EMBEDDING_MODEL_NAME, max_tokens=400, merge_peers=True)
    return _CHUNKER


def _next(number: str) -> str:
    """5 -> 6, 1.2.1 -> 1.2.2, B -> C."""
    if number.isalpha():
        return chr(ord(number) + 1)
    *parents, last = number.split(".")
    return ".".join([*parents, str(int(last) + 1)])


def _kind(number: str) -> str:
    """Headings continue only headings numbered the same way: letters, or numbers with as many levels."""
    return "huruf" if number.isalpha() else f"angka{number.count('.')}"


def _heading_number(item: Any) -> str | None:
    """The marker of a list item that looks like a heading: "6.", "1.2.2", "C."; short words, not a sentence or a blank."""
    if not isinstance(item, ListItem) or item.children:
        return None
    marker = _LIST_MARKER.match((item.marker or "").strip())
    text = " ".join(item.text.split())
    if not marker or not text or len(text.split()) > _MAX_HEADING_WORDS or text[-1] in ".:;," \
            or _FILL_IN.search(text) or not any(char.isalpha() for char in text):
        return None
    return marker.group(1)


def _heading_run(items: list[Any], last: dict[str, tuple[str, int]]) -> list[tuple[Any, str, int]]:
    """The headings closing a list, as (item, number, level); empty when the list ends with ordinary items.

    The first one continues the last heading numbered the same way (5 -> 6, 1.2.1 -> 1.2.2, B -> C). The ones after it
    continue too, or open a new sequence right under it ("1.2.2 Permasalahan", "A. Konektivitas Digital",
    "1. Broadband").
    """
    for start in range(len(items)):
        seen = dict(last)
        run: list[tuple[Any, str, int]] = []
        for item in items[start:]:
            number = _heading_number(item)
            previous = seen.get(_kind(number)) if number else None
            if number and previous and _next(previous[0]) == number:
                level = previous[1]
            elif number and run and number in ("1", "A"):
                level = run[-1][2]
            else:
                break
            seen[_kind(number)] = (number, level)
            run.append((item, number, level))
        else:
            if run:
                return run
    return []


def _law_heading(text: str) -> str | None:
    """"Pasal", "BAB", "Bagian" or "Paragraf" when `text` is only such a heading, else None."""
    found = _LAW_HEADING.fullmatch(" ".join(text.split()))
    return next(word for word in found.groups() if word) if found else None


def _as_heading(doc: DoclingDocument, item: TextItem, title: str, level: int, parent: Any) -> SectionHeaderItem:
    """Put a section heading with `title` in the place of `item` (same reference, pages and position in its parent)."""
    fields = {key: value for key, value in dict(item).items() if key in SectionHeaderItem.model_fields and key != "label"}
    heading = SectionHeaderItem(**{**fields, "text": title, "orig": title, "level": level, "parent": parent})
    doc.texts[int(item.self_ref.rsplit("/", 1)[1])] = heading
    return heading


def promote_missed_headings(doc: DoclingDocument) -> list[str]:
    """Turn list items and lines that are really section headings into headings; returns their text.

    After a numbered list Docling may read the next heading as one more item of that list ("6. Penyiaran" closing
    the "1) 2) 3)" list under "5. Pos dan Logistik"). The chunker then labels the whole new section with the
    previous heading. Only headings closing a list are taken (see ``_heading_run``); they keep the level of the
    heading they continue and move right after the list, where the section text follows.

    Docling may also read a regulation heading standing alone on its line ("Pasal 1" above the definitions) as plain
    text; such a line becomes a heading with the level of the previous heading of its kind (Pasal, BAB, ...), and
    the first level otherwise. Changes `doc` in place.
    """
    last: dict[str, tuple[str, int]] = {}  # _kind -> (number of the last such heading, its level)
    law_levels: dict[str, int] = {}  # "Pasal"/"BAB"/... -> level of the last such heading
    done: set[str] = set()
    promoted: list[str] = []
    for item, _ in list(doc.iterate_items()):
        if isinstance(item, SectionHeaderItem):
            found = _HEADING_NUMBER.match(item.text)
            if found:
                last[_kind(found.group(1))] = (found.group(1), item.level)
            if kind := _law_heading(item.text):
                law_levels[kind] = item.level
            continue
        if isinstance(item, TextItem) and item.label == DocItemLabel.TEXT and (kind := _law_heading(item.text)):
            title = " ".join(item.text.split())
            _as_heading(doc, item, title, law_levels.setdefault(kind, 1), item.parent)
            promoted.append(title)
            continue
        group = item.parent.resolve(doc) if isinstance(item, ListItem) and item.parent else None
        if not isinstance(group, GroupItem) or group.parent is None or group.self_ref in done:
            continue
        done.add(group.self_ref)
        run = _heading_run([child.resolve(doc) for child in group.children], last)
        outer = group.parent.resolve(doc)
        position = outer.children.index(group.get_ref()) + 1
        for listed, number, level in run:
            text = " ".join(listed.text.split())
            title = f"{number}{'' if '.' in number else '.'} {text}"  # "6. Penyiaran", "1.2.2 Permasalahan ..."
            heading = _as_heading(doc, listed, title, level, group.parent)
            group.children.remove(listed.get_ref())
            outer.children.insert(position, heading.get_ref())
            position += 1
            last[_kind(number)] = (number, level)
            promoted.append(title)
    return promoted


def _pages(item: Any) -> list[int]:
    return sorted({prov.page_no for prov in getattr(item, "prov", None) or []})


def _header_rows(grid: list[list[Any]]) -> set[int]:
    """Indexes of the header block among the first rows.

    Rows above it (SBM puts "2. SATUAN BIAYA TRANSPORTASI ..." over the column names) stay in the
    body as section rows. A row numbering the columns belongs to the header even when TableFormer
    did not flag it; a flagged row opening with "9.4.4" is data.
    """
    found: set[int] = set()
    for r, row in enumerate(grid[:_HEADER_SEARCH_ROWS]):
        texts = [c.text.strip() for c in row if c.text.strip()]
        if not texts:
            continue
        flagged = all(c.column_header for c in row if c.text.strip()) and not _DATA_NUMBER.match(texts[0])
        if flagged or numbers_only(texts):
            found.add(r)
        elif found:
            break  # data after the header
    return found


def _table_chunks(doc: DoclingDocument) -> list[dict[str, Any]]:
    """One chunk per table row, carrying the section path across page breaks.

    A table split over pages comes back as one table per page. A header-less piece with the same
    width joins the previous table. A piece repeating the previous table's header right after it
    (nothing in between) is read with its own header, since TableFormer may split its columns
    differently, but continues the previous table's section path.
    """
    groups: list[dict[str, Any]] = []
    headings: dict[int, str] = {}
    between = False  # text since the previous table: a repeated header after it starts a new table
    for item, _ in doc.iterate_items():
        if isinstance(item, (TitleItem, SectionHeaderItem)):
            level = getattr(item, "level", 0) if isinstance(item, SectionHeaderItem) else 0
            headings = {k: v for k, v in headings.items() if k < level} | {level: item.text}
            between = True
            continue
        if not isinstance(item, TableItem):
            between = between or bool((getattr(item, "text", "") or "").strip())
            continue
        if not item.data.grid:
            continue
        grid = item.data.grid
        header_rows = _header_rows(grid)
        # Header spans repeat in every column (labels); body spans keep text in their first column only.
        rows = [[c.text if r in header_rows or c.start_col_offset_idx == j else "" for j, c in enumerate(row)]
                for r, row in enumerate(grid)]
        pages = _pages(item)
        previous = groups[-1] if groups else None
        if not header_rows and previous and previous["width"] == item.data.num_cols:
            previous["body"] += [(pages, row) for row in rows]
            between = False
            continue
        header = [row for r, row in enumerate(rows) if r in header_rows]
        continues = bool(previous and not between and header_rows and header_key(header) == previous["key"])
        caption = item.caption_text(doc)
        groups.append({
            "width": item.data.num_cols,
            "key": header_key(header),
            "stack": previous["stack"] if continues else [],
            "headings": [headings[k] for k in sorted(headings)] + ([caption] if caption else []),
            "header": header,
            "body": [(pages, row) for r, row in enumerate(rows) if r not in header_rows],
        })
        between = False
    chunks = []
    for group in groups:
        body = group["body"]
        for index, path, text in table_rows(group["header"], [row for _, row in body], group["stack"]):
            chunks.append({"text": text, "page_numbers": body[index][0], "headings": group["headings"] + path})
    return chunks


def chunk_document(doc: DoclingDocument, filename: str, *, with_tables: bool = True) -> list[dict[str, Any]]:
    """Narrative text through HybridChunker, tables row by row (HybridChunker cut them mid-row).

    `with_tables=False` keeps only the text: tables are still left out of the narrative chunks.
    """
    doc = doc.model_copy(deep=True)  # the caller's document (and its cached JSON) stays complete
    promoted = promote_missed_headings(doc)
    if promoted:
        logger.info("'%s': %d butir daftar dibaca sebagai judul bagian: %s", filename, len(promoted), "; ".join(promoted))
    table_chunks = _table_chunks(doc) if with_tables else []
    doc.delete_items(node_items=list(doc.tables))
    chunker = get_chunker()
    chunks: list[dict[str, Any]] = []
    for chunk in chunker.chunk(doc):
        text = (getattr(chunk, "text", None) or "").strip()
        if not text:
            continue
        meta = chunk.meta
        chunks.append({
            "text": text,
            "page_numbers": sorted({p for item in meta.doc_items or [] for p in _pages(item)}),
            "headings": [str(h) for h in meta.headings or []],
        })
    chunks += table_chunks
    return [{**c, "chunk_index": i, "filename": filename, "metadata": {}} for i, c in enumerate(chunks)]


def convert_pdf(pdf_path: str | Path, category: str | None = None) -> dict[str, Any]:
    """Convert a PDF, DOCX or XLSX file to a normalized chunk dict.

    DOCX has no page layout, so its chunks carry empty page_numbers; for XLSX the "page" is the
    visible sheet number. Categories in TABLE_ROWS_NOT_EMBEDDED keep their text only. Returns a
    dict in the shape expected by pipeline.normalize_chunks():

        {"chunks": [{"text", "chunk_index", "page_numbers", "headings", "filename", "metadata"}, ...]}
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix not in {".pdf", ".docx", ".xlsx"}:
        raise ValueError(f"Only PDF, DOCX or XLSX input is supported, got: {path.suffix}")

    with_tables = category not in TABLE_ROWS_NOT_EMBEDDED
    if suffix == ".xlsx" and not with_tables:
        raise ValueError("XLSX SBM/BAS hanya berisi tabel; angka SBM/BAS diperiksa dari JSON tabel acuan "
                         "(PRD K-28), bukan dari dokumen acuan")
    chunks = (xlsx_chunks(path) if suffix == ".xlsx"
              else chunk_document(convert_document(path), path.name, with_tables=with_tables))
    if not chunks:
        raise ValueError(f"Docling produced no chunks from '{path.name}'")

    logger.info("Converted '%s': %d chunks", path.name, len(chunks))
    return {"chunks": chunks}
