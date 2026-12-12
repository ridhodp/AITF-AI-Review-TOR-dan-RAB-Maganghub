#!/usr/bin/env python3
"""Langkah 2: jalankan tor_extract.extract pada semua TOR accepted dan tandai masalah."""
from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

from pypdf import PdfReader, PdfWriter

DATA = Path(__file__).resolve().parents[1]
WORKTREE = DATA.parent
AITF = Path("/Users/rpurusa/Downloads/aitf")
sys.path.insert(0, str(WORKTREE / "04-llm" / "src"))
from tor_extract import extract  # noqa: E402

OUT = DATA / "extracted"
TIMELINE = ("timeline", "jadwal", "waktu pelaksanaan", "kurun waktu")


def doc_id(row: dict) -> str:
    return row["base_doc_id"] + "__" + (row["year"] or "na") + "__" + row["sha256"][:8]


def source_pdf(row: dict, tmp: Path) -> Path:
    path = AITF / row["path"]
    if row["page_start"] == "1" and int(row["page_end"]) == int(row["pages"] or 0):
        return path
    writer = PdfWriter()
    reader = PdfReader(str(path))
    for i in range(int(row["page_start"]) - 1, int(row["page_end"])):
        writer.add_page(reader.pages[i])
    part = tmp / (doc_id(row).replace("#", "_") + ".pdf")
    with part.open("wb") as f:
        writer.write(f)
    return part


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rows = [r for r in csv.DictReader((DATA / "inventory.csv").open(encoding="utf-8")) if r["status"] == "accepted"]
    report = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, row in enumerate(rows, 1):
            did = doc_id(row)
            target = OUT / f"{did}.json"
            flags = []
            try:
                if target.exists():
                    sections = json.loads(target.read_text(encoding="utf-8"))["sections"]
                else:
                    sections = extract(str(source_pdf(row, Path(tmp))))
                    target.write_text(json.dumps({"document_id": did, "base_doc_id": row["base_doc_id"],
                                                  "path": row["path"], "sections": sections},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as exc:
                sections, flags = [], [f"error:{type(exc).__name__}"]
            text = "\n".join(s["teks"] for s in sections)
            if len(text) < 1000:
                flags.append("teks_kosong")
            if len(sections) < 3:
                flags.append("section_sedikit")
            if "jadwal tidak terbaca" in text:
                flags.append("jadwal_tidak_terbaca")
            sched = [s for s in sections if "schedule" in s["jenis"]]
            if not sched:
                flags.append("tanpa_jadwal_berwarna")
            if not any(any(k in s["bagian"].lower() for k in TIMELINE) for s in sections):
                flags.append("tanpa_heading_timeline")
            report.append({"document_id": did, "path": row["path"], "sections": len(sections),
                           "chars": len(text), "schedule_sections": len(sched), "flags": ";".join(flags)})
            bar = "█" * (20 * i // len(rows))
            print(f"\r[{bar:<20}] {i}/{len(rows)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)
    with (DATA / "extraction_report.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(report[0]))
        w.writeheader()
        w.writerows(report)


if __name__ == "__main__":
    main()
