#!/usr/bin/env python3
"""Cek struktur TOR v3. Argumen: nomor batch, atau tanpa argumen untuk semua."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
V3 = DATA / "v3"
LEAK = re.compile(r"sintetis|synthetic|tidak_ada|tanpa_kategori|a1_keterkaitan|\bmanifest\b|NOT_PASS|NOT_MATCH", re.I)


def check(m):
    path, errs = V3 / "docs" / f"{m['document_id']}.json", []
    if not path.exists():
        return ["file tidak ada"]
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"JSON: {exc}"]
    for key, want in (("document_id", m["document_id"]), ("base_doc_id", m["document_id"]),
                      ("source_doc_id", m["style_source"]), ("scenario", "generated"), ("synthetic", True)):
        if d.get(key) != want:
            errs.append(f"{key} harus {want}")
    if "path" not in d:
        errs.append("path kosong")
    secs = d.get("sections") or []
    if not secs or secs[0].get("bagian") != "Sampul":
        errs.append("section pertama harus Sampul")
    for s in secs:
        if not (isinstance(s.get("bagian"), str) and isinstance(s.get("teks"), str) and isinstance(s.get("halaman"), list)
                and isinstance(s.get("jenis"), list)):
            errs.append(f"section rusak: {s.get('bagian')}")
    text = "\n".join(s.get("teks", "") for s in secs)
    words = len(text.split())
    if not 400 <= words <= 2500:
        errs.append(f"panjang {words} kata")
    if LEAK.search(text):
        errs.append("label bocor ke teks: " + LEAK.search(text).group(0))
    body = re.sub(r"Fiktif|@contoh\.test", "", text) if m["fake_pii"] else text
    if not m["fake_pii"] and re.search(r"(?<!\d)\d{18}(?!\d)|@|Fiktif", body):
        errs.append("data pribadi palsu di dokumen yang tidak diminta")
    if m["fake_pii"] and "Fiktif" not in text:
        errs.append("fake_pii belum ditambahkan")
    return errs


def main():
    batch = int(sys.argv[1]) if len(sys.argv) > 1 else None
    rows = [json.loads(l) for l in (V3 / "manifest.jsonl").open(encoding="utf-8")]
    rows = [r for r in rows if batch is None or r["batch"] == batch]
    bad = {r["document_id"]: e for r in rows if (e := check(r))}
    for k, v in bad.items():
        print(k, v)
    print("OK" if not bad else f"GAGAL {len(bad)}", f"{len(rows) - len(bad)}/{len(rows)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
