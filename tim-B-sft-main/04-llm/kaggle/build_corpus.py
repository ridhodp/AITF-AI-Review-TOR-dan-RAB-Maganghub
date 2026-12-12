#!/usr/bin/env python3
"""Build a small, self-contained corpus for the Kaggle demo.

This is demo-only extraction, not production ingestion. Production chunking
belongs to the extraction team's `ingestion-data-acuan` repository.

Usage:
    python3 04-llm/kaggle/build_corpus.py --out <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "01-source-data"

# In-scope reference documents per the planning-bureau Drive marking (update Oct 2026,
# see 01-source-data/reference-update-2026-10/README.md). RPJMN, RKP, and full PKPN
# are marked "tidak perlu diekstrak" and stay out.
UPDATE = "reference-update-2026-10"
REFERENCE_FILES = [
    "reference/02. Renstra (Permenkomdigi 16_2025)/1766139110-PM_16_Tahun_2025_Renstra_Komdigi_2025_2029_JDIH_.pdf",
    "reference/Lampiran 1_Matriks Kinerja dan Pendanaan Kementerian Komunikasi dan Digital 2025-2029 no allc.xlsx",
    "reference/04. Tabel SBM dan Bagan Akun standar/SBM 2026 - PMK 032 2025.pdf",
    "reference/04. Tabel SBM dan Bagan Akun standar/KODE AKUN STANDAR KEP DIRJEN PERBENDAHARAAN 331.pdf",
    f"{UPDATE}/PMK-054-2026-SBM2027.pdf",
    f"{UPDATE}/KMK-296-2026-Rincian-Biaya-Masukan-TA2027.pdf",
    f"{UPDATE}/draft kepmen v3.docx",
    "reference/2026_PMK_041 (Perubahan PMK 107_2024).pdf",
    f"{UPDATE}/PMK-41-2026-summary-v1.pdf",
    f"{UPDATE}/Perpres-39-2019-Satu-Data.pdf",
    f"{UPDATE}/Perpres-83-2025.pdf",
    f"{UPDATE}/Daftar-Direktif-Presiden.pdf",
    "reference/8 kluster program kerja prioritas nasional.pdf",
    f"{UPDATE}/Lampiran-I-SBPI-TA2027.pdf",
]

CHUNK_WORDS = 180
CHUNK_OVERLAP = 30


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def chunk(text: str) -> list[str]:
    words = text.split()
    out, start = [], 0
    while start < len(words):
        end = min(start + CHUNK_WORDS, len(words))
        if end < len(words):
            for j in range(end, start + max(CHUNK_OVERLAP + 1, int(CHUNK_WORDS * 0.7)), -1):
                if re.search(r"[.!?;:]$", words[j - 1]):
                    end = j
                    break
        out.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return [c for c in out if c.strip()]


def extract_pdf(path: Path) -> list[dict]:
    from pypdf import PdfReader

    # Scanned PDFs carry no text layer; a sidecar `<name>.ocr.txt` (pages split by \f) replaces it.
    sidecar = path.with_name(path.name + ".ocr.txt")
    if sidecar.exists():
        pages = sidecar.read_text(encoding="utf-8").split("\f")
    else:
        pages = [page.extract_text() or "" for page in PdfReader(path).pages]
    blocks = []
    for page_no, raw in enumerate(pages, 1):
        text = clean(raw)
        if len(text) >= 40:
            blocks.append({"page": page_no, "section": None, "text": text})
    return blocks


def extract_docx(path: Path) -> list[dict]:
    from docx import Document

    doc = Document(path)
    blocks, section = [], "Dokumen"
    for paragraph in doc.paragraphs:
        text = clean(paragraph.text)
        if not text:
            continue
        if "heading" in (paragraph.style.name or "").lower():
            section = text
        blocks.append({"page": None, "section": section, "text": text})
    for table_no, table in enumerate(doc.tables, 1):
        for row_no, row in enumerate(table.rows, 1):
            text = " | ".join(dict.fromkeys(clean(c.text) for c in row.cells if clean(c.text)))
            if text:
                blocks.append({"page": None, "section": f"Tabel {table_no} baris {row_no}", "text": text})
    return blocks


def extract_xlsx(path: Path) -> list[dict]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    blocks = []
    for sheet in workbook.worksheets:
        for row_no, row in enumerate(sheet.iter_rows(values_only=True), 1):
            text = " | ".join(clean(str(v)) for v in row if v not in (None, ""))
            if text:
                blocks.append({"page": None, "section": f"{sheet.title} baris {row_no}", "text": text})
    return blocks


EXTRACTORS = {".pdf": extract_pdf, ".docx": extract_docx, ".xlsx": extract_xlsx}


def document_id(relative: str) -> str:
    return "DOC-" + hashlib.sha1(relative.encode()).hexdigest()[:12]


def role_for(relative: str) -> tuple[str, str]:
    if relative.startswith("tor/"):
        return "TOR", "object"
    if relative.startswith("rab/"):
        return "RAB", "object"
    return "REFERENCE", "final"


def build(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    documents, chunks = [], []
    targets = [("tor/masked/HASILv4MASK.pdf", "TOR pilot")]
    targets += [(f"rab/masked/{p.name}", "RAB masked") for p in sorted((SOURCE / "rab/masked").glob("*.pdf"))]
    targets += [(rel, "Dokumen acuan") for rel in REFERENCE_FILES]

    for relative, label in targets:
        path = SOURCE / relative
        if not path.exists():
            print(f"SKIP missing: {relative}")
            continue
        extractor = EXTRACTORS.get(path.suffix.lower())
        if not extractor:
            print(f"SKIP unsupported: {relative}")
            continue
        try:
            blocks = extractor(path)
        except Exception as exc:
            print(f"ERROR {relative}: {type(exc).__name__}: {exc}")
            continue
        role, authority = role_for(relative)
        doc_id = document_id(relative)
        count = 0
        for block_index, block in enumerate(blocks):
            for chunk_index, text in enumerate(chunk(block["text"])):
                chunks.append({
                    "chunk_id": f"{doc_id}-{block_index}-{chunk_index}",
                    "document_id": doc_id,
                    "document_version_id": f"{doc_id}-v1",
                    "title": path.stem,
                    "category": label,
                    "role": role,
                    "authority": authority,
                    "applicability": "confirmed",
                    "source_file": path.name,
                    "source_path": relative,
                    "page_numbers": [block["page"]] if block["page"] else [],
                    "headings": [block["section"]] if block["section"] else [],
                    "chunk_index": chunk_index,
                    "text": text,
                })
                count += 1
        documents.append({
            "document_id": doc_id,
            "document_version_id": f"{doc_id}-v1",
            "role": role,
            "authority": authority,
            "title": path.stem,
            "source_file": path.name,
            "source_path": relative,
            "blocks": len(blocks),
            "chunks": count,
        })
        print(f"{relative}: {len(blocks)} blocks, {count} chunks")

    (out / "chunks.jsonl").write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n", encoding="utf-8"
    )
    (out / "manifest.json").write_text(
        json.dumps({
            "schema_version": "aitf.corpus.v1",
            "scope_note": "Sesuai tanda biro perencanaan (update Okt 2026): RPJMN, RKP, PKPN versi full dikecualikan.",
            "chunk_words": CHUNK_WORDS,
            "chunk_overlap": CHUNK_OVERLAP,
            "documents": documents,
            "chunk_count": len(chunks),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"total: {len(documents)} documents, {len(chunks)} chunks -> {out}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.out)


if __name__ == "__main__":
    main()
