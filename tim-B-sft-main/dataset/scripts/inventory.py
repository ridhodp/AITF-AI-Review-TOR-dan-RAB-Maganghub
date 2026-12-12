#!/usr/bin/env python3
"""Langkah 1 brief dataset: inventaris PDF TOR, SHA-256, dan deduplikasi isi."""
from __future__ import annotations

import csv
import hashlib
import re
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path("/Users/rpurusa/Downloads/aitf/01-source-data")
OUT = Path(__file__).resolve().parents[1] / "inventory.csv"
SOURCES = [
    ROOT / "tor/masked/1 Oktober 2025",
    *sorted((ROOT / "drive-sync").glob("tor-masking-*")),
    ROOT / "drive-sync/pasangan-tor-rab",
]
RO_RE = re.compile(r"\b(\d{3}\.[A-Z]{2}\.\d{4}\.[A-Z]{3}\.\d{3})\b")
YEAR_RE = re.compile(r"\b(202[5-8])\b")
TOR_HEAD_RE = re.compile(r"KERANGKA\s+ACUAN\s+KERJA|TERM\s+OF\s+REFERENCE", re.I)
FOOTER_RE = re.compile(r"[^\n]*(BSrE|Balai Besar Sertifikasi Elektronik|ditandatangani secara elektronik)[^\n]*", re.I)
SIM = 0.95


def is_tor(path: Path, source: Path) -> bool:
    if source.name != "pasangan-tor-rab":
        return True
    name = path.name.upper()
    return "TOR" in name and "RAB" not in name


def read_text(path: Path) -> tuple[str, int]:
    reader = PdfReader(str(path))
    pages = [(p.extract_text() or "") for p in reader.pages]
    return "\n".join(pages), len(pages)


def normalize(text: str) -> str:
    text = FOOTER_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text.lower()).strip()


def shingles(text: str, k: int = 5) -> set[int]:
    words = text.split()
    return {hash(" ".join(words[i:i + k])) for i in range(max(1, len(words) - k + 1))}


def jaccard(a: set[int], b: set[int]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def main() -> None:
    rows = []
    for source in SOURCES:
        for path in sorted(source.rglob("*.pdf")):
            if not is_tor(path, source):
                continue
            data = path.read_bytes()
            row = {"path": str(path.relative_to(ROOT.parent)), "sha256": hashlib.sha256(data).hexdigest(),
                   "ro_code": "", "year": "", "base_doc_id": "", "pages": 0, "chars": 0,
                   "status": "accepted", "reason": ""}
            try:
                text, row["pages"] = read_text(path)
            except Exception as exc:  # PDF rusak
                row.update(status="rejected", reason=f"pdf_error: {type(exc).__name__}")
                rows.append((row, set()))
                continue
            norm = normalize(text)
            row["chars"] = len(norm)
            codes_name = RO_RE.findall(path.name)
            codes_text = RO_RE.findall(text)
            code = (codes_name or codes_text or [""])[0]
            years = YEAR_RE.findall(path.name) or YEAR_RE.findall(text[:3000])
            row["ro_code"] = code
            row["year"] = years[0] if years else ""
            row["base_doc_id"] = code
            if len(norm) < 500:
                row.update(status="rejected", reason="teks kosong/scan (<500 karakter)")
            elif len(set(codes_text)) > 1 and len(TOR_HEAD_RE.findall(text)) > 1:
                row.update(status="multi_tor", reason=f"{len(TOR_HEAD_RE.findall(text))} judul KAK; RO: {sorted(set(codes_text))}")
            rows.append((row, shingles(norm) if row["status"] != "rejected" else set()))
        print(f"{source.name}: {len(rows)} kumulatif", file=sys.stderr)

    kept: list[tuple[dict, set[int]]] = []
    seen_hash: dict[str, str] = {}
    for row, sh in rows:
        if row["status"] == "rejected":
            continue
        if row["sha256"] in seen_hash:
            row.update(status="duplicate", reason=f"hash sama: {seen_hash[row['sha256']]}")
            continue
        seen_hash[row["sha256"]] = row["path"]
        match = next(((r, s) for r, s in kept if jaccard(sh, s) >= SIM), None)
        if match:
            row.update(status="duplicate", reason=f"teks mirip {jaccard(sh, match[1]):.3f}: {match[0]['path']}")
            continue
        kept.append((row, sh))

    for row, _ in rows:
        if not row["base_doc_id"]:
            row["base_doc_id"] = "NOCODE-" + row["sha256"][:10]
            if row["status"] == "accepted":
                row["reason"] = "kode RO tidak ditemukan; base_doc_id dari hash"

    fields = ["path", "sha256", "ro_code", "year", "base_doc_id", "pages", "chars", "status", "reason"]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row, _ in rows:
            w.writerow(row)
    print(f"tulis {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
