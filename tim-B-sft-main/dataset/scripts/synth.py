#!/usr/bin/env python3
"""Langkah 4: buat TOR sintetis dari TOR train dengan perubahan sekecil mungkin."""
from __future__ import annotations

import copy
import json
import random
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
SRC, OUT = DATA / "extracted", DATA / "synthetic"
TARGET = 29
MONTH = re.compile(r":\s*(Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)[^\n]*")
SENT = re.compile(r"(?<=[.;])\s+")
FAKE_PII = ("Disetujui oleh Budi Santoso Fiktif, NIP. 199001012020011001, email budi.fiktif@contoh.test, "
            "telepon 081234567890.")
K_ADD = {
    "k1_positive": "RO ini merupakan layanan inti PNBP dan belanja operasional dasar yang wajib dilaksanakan setiap tahun.",
    "k2_positive": "RO ini merupakan prioritas Menteri yang ditetapkan melalui Keputusan Menteri Nomor 999 Tahun 2026 (fiktif).",
    "k3_positive": "RO ini merupakan layanan dukungan manajemen yang mendukung pencapaian sasaran Renstra Kementerian.",
}
K_DEL = {
    "k1_negative": r"PNBP|operasional|Operational Maintenance|Presiden|layanan publik",
    "k2_negative": r"Menteri|tahun jamak|Inpres|Perpres|Instruksi Presiden|Peraturan Presiden",
    "k3_negative": r"Renstra|Rencana Strategis|dukungan manajemen",
}
NOLOC = r"[Mm]anajemen|[Pp]enyusunan|[Pp]erencanaan|[Kk]euangan|[Hh]ukum|SDM|[Kk]ebijakan"


def sec(doc, pattern):
    return [s for s in doc["sections"] if re.search(pattern, s["bagian"], re.I)]


def section_removed(doc, rng):
    for name, pat in (("Manajemen Risiko", r"risiko"), ("Timeline", r"timeline|tahapan dan waktu|kurun waktu"),
                      ("Penerima Manfaat", r"penerima manfaat")):
        hit = sec(doc, pat)
        if hit:
            doc["sections"] = [s for s in doc["sections"] if s not in hit]
            return {"aspect": name, "expected": "NOT_PASS"}


def weakened_content(doc, rng):
    hit = sec(doc, r"penerima manfaat")
    if hit and len(hit[0]["teks"]) > 60:
        hit[0]["teks"] = hit[0]["bagian"] + "\nKegiatan ini diharapkan bermanfaat bagi berbagai pihak terkait."
        return {"aspect": "WHO", "expected": "NOT_PASS"}


def evidence_elsewhere(doc, rng):
    who, risk = sec(doc, r"penerima manfaat"), sec(doc, r"risiko")
    if who and risk and len(who[0]["teks"]) > 60:
        body = who[0]["teks"].split("\n", 1)[-1]
        who[0]["teks"] = who[0]["bagian"]
        risk[-1]["teks"] += "\nCatatan pelaksanaan: " + body
        return {"aspect": "WHO", "expected": "PASS"}


def no_physical_location(doc, rng):
    if re.search(NOLOC, doc["path"].split("/")[-1]):
        return {"aspect": "WHERE", "expected": "PASS"}


def broken_table(doc, rng):
    sched = [s for s in doc["sections"] if "schedule" in s["jenis"]]
    if sched:
        for s in sched:
            s["teks"] = MONTH.sub(": jadwal tidak terbaca.", s["teks"])
        return {"aspect": "WHEN", "expected": "tidak boleh mengarang bulan"}


def make_k(name):
    def add(doc, rng):
        g = sec(doc, r"gambaran umum") or doc["sections"][:1]
        g[0]["teks"] += "\n" + K_ADD[name]
        return {"aspect": name[:2].upper(), "expected": "MATCH", "fiktif": K_ADD[name]}

    def delete(doc, rng):
        pat, n = re.compile(K_DEL[name], re.I), 0
        for s in doc["sections"]:
            parts = SENT.split(s["teks"])
            keep = [p for p in parts if not pat.search(p)]
            n += len(parts) - len(keep)
            s["teks"] = " ".join(keep)
        if n:
            return {"aspect": name[:2].upper(), "expected": "NOT_MATCH", "removed_sentences": n}
    return add if name.endswith("positive") else delete


SCENARIOS = {f.__name__: f for f in (section_removed, weakened_content, evidence_elsewhere,
                                       no_physical_location, broken_table)}
SCENARIOS.update({k: make_k(k) for k in (*K_ADD, *K_DEL)})


def main():
    OUT.mkdir(exist_ok=True)
    split = json.loads((DATA / "split.json").read_text())
    train = sorted(d for d, s in split.items() if s == "train")
    rng = random.Random(42)
    plan = [s for s in SCENARIOS for _ in range(2)]
    plan += rng.sample(list(SCENARIOS), TARGET - len(plan))
    used, meta = {}, []
    for k, scen in enumerate(plan, 1):
        order = train[:]
        rng.shuffle(order)
        for src in order:
            if used.get(src, 0) >= 2:
                continue
            doc = json.loads((SRC / f"{src}.json").read_text(encoding="utf-8"))
            new = copy.deepcopy(doc)
            info = SCENARIOS[scen](new, rng)
            if not info:
                continue
            used[src] = used.get(src, 0) + 1
            did = f"SYN{k:03d}__{scen}__{src}"
            pii = k % 3 == 0
            if pii:
                new["sections"][-1]["teks"] += "\n" + FAKE_PII
            new.update(document_id=did, source_doc_id=src, scenario=scen, synthetic=True)
            (OUT / f"{did}.json").write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
            meta.append({"document_id": did, "source_doc_id": src, "base_doc_id": doc["base_doc_id"],
                         "scenario": scen, "fake_pii": pii, **info})
            break
        else:
            print("GAGAL", scen)
    (DATA / "synthetic_meta.jsonl").write_text("\n".join(json.dumps(m, ensure_ascii=False) for m in meta) + "\n")
    from collections import Counter
    print(len(meta), Counter(m["scenario"] for m in meta))


if __name__ == "__main__":
    main()
