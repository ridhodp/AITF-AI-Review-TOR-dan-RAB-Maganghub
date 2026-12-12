#!/usr/bin/env python3
"""Tetapkan base_doc_id untuk TOR accepted: kode RO pendek, lalu kemiripan teks lintas tahun.

Kode RO pendek (`7437.BAH.U00`) dipakai supaya `059.GK.7437.BAH.U00` 2026 dan file 2027
tanpa prefiks tetap satu base. Dokumen tanpa kode dikelompokkan bila shingle Jaccard >= PAIR_SIM.
Hasil pasangan teks ditulis ke pairing_review.csv untuk dicek manual.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from pypdf import PdfReader

from inventory import normalize, shingles, jaccard

DATA = Path(__file__).resolve().parents[1]
ROOT = DATA.parents[0]
AITF = Path("/Users/rpurusa/Downloads/aitf")
SHORT = re.compile(r"\b(\d{4}\.[A-Z]{3}\.[A-Z0-9]{3})\b")
PAIR_SIM = 0.5
# PDF berisi lebih dari satu TOR: path -> halaman awal tiap TOR (1-based)
MULTI = {"059.GK.7450.DCA.002 TOR DCA PNBP Aparatur 2026 (1).pdf": [1, 9]}


def main() -> None:
    rows = list(csv.DictReader((DATA / "inventory.csv").open(encoding="utf-8")))
    acc = [r for r in rows if r["status"] == "accepted"]
    texts = {}
    for r in acc:
        pages = [(p.extract_text() or "") for p in PdfReader(str(AITF / r["path"])).pages]
        name = r["path"].split("/")[-1]
        code = (SHORT.findall(name) or SHORT.findall(" ".join(pages[:3])) or [""])[0]
        r["ro_code"] = r["ro_code"] or code
        r["base_doc_id"] = code
        r["page_start"], r["page_end"] = "1", str(len(pages))
        texts[r["path"]] = shingles(normalize(" ".join(pages)))

    parent = {r["path"]: r["path"] for r in acc}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    review = []
    for i, a in enumerate(acc):
        for b in acc[i + 1:]:
            if a["base_doc_id"] and b["base_doc_id"]:
                continue  # dua-duanya punya kode: kode yang menentukan
            s = jaccard(texts[a["path"]], texts[b["path"]])
            if s >= PAIR_SIM:
                parent[find(a["path"])] = find(b["path"])
                review.append({"a": a["path"], "b": b["path"], "jaccard": f"{s:.3f}",
                               "year_a": a["year"], "year_b": b["year"]})

    groups: dict[str, list[dict]] = {}
    for r in acc:
        groups.setdefault(find(r["path"]), []).append(r)
    for members in groups.values():
        code = next((m["base_doc_id"] for m in members if m["base_doc_id"]), "")
        base = code or "NOCODE-" + min(m["sha256"] for m in members)[:10]
        for m in members:
            m["base_doc_id"] = base

    extra = []
    for r in acc:
        starts = MULTI.get(r["path"].split("/")[-1])
        if not starts:
            continue
        ends = [s - 1 for s in starts[1:]] + [int(r["page_end"])]
        r["status"] = "multi_tor"
        r["reason"] = f"dipisah halaman {starts}"
        for k, (s, e) in enumerate(zip(starts, ends), 1):
            extra.append({**r, "status": "accepted", "page_start": str(s), "page_end": str(e),
                          "reason": f"bagian {k} dari multi_tor", "base_doc_id": f"{r['base_doc_id']}#{k}"})

    fields = ["path", "sha256", "ro_code", "year", "base_doc_id", "pages", "chars", "page_start", "page_end",
              "status", "reason"]
    out = rows + extra
    with (DATA / "inventory.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    with (DATA / "pairing_review.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["a", "b", "jaccard", "year_a", "year_b"])
        w.writeheader()
        w.writerows(review)
    accepted = [r for r in out if r["status"] == "accepted"]
    print("accepted", len(accepted), "base unik", len({r["base_doc_id"] for r in accepted}),
          "nocode", sum(r["base_doc_id"].startswith("NOCODE") for r in accepted), "pasangan teks", len(review))


if __name__ == "__main__":
    main()
