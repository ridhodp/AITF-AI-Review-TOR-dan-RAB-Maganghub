#!/usr/bin/env python3
"""Tambahan 200 TOR sintetis (v2). Tiap dokumen: 1 skenario S2 + 1-2 skenario S1, supaya kelas minoritas bertambah.

Hanya memakai TOR train sebagai sumber. Dataset v1 tidak diubah; hasil ditulis ke dataset/v2/.
"""
from __future__ import annotations

import copy
import json
import math
import random
import re
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
SRC, V2 = DATA / "extracted", DATA / "v2"
OUT = V2 / "synthetic"
TARGET = 200
SENT = re.compile(r"(?<=[.;])\s+")
MONTH = re.compile(r":\s*(Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)[^\n]*")
FIELD = r"pelatihan|survei|lapangan|luring|workshop|bimtek|visitasi|sosialisasi"
INTERNAL = r"[Mm]anajemen|[Pp]enyusunan|[Pp]erencanaan|[Kk]euangan|[Hh]ukum|SDM|[Kk]ebijakan|BMN|[Kk]earsipan|[Rr]egulasi"
LOCATION = r"lokasi|bertempat|lokus|\bdi (?:Jakarta|Bandung|Surabaya|Yogyakarta|Medan|Makassar|Bali|Batam|kota|provinsi|kabupaten)"
GENERIC = {
    "what": ("Kegiatan ini dilaksanakan untuk mendukung kinerja organisasi pada tahun anggaran berjalan.",
             "Dokumen ini disusun sebagai pedoman umum pelaksanaan kegiatan unit kerja."),
    "why": ("Kegiatan ini dilaksanakan sesuai rencana kerja unit.",
            "Pelaksanaan kegiatan mengikuti ketentuan yang berlaku."),
    "how": ("Pelaksanaan kegiatan akan disesuaikan dengan kebutuhan.",
            "Rincian pelaksanaan akan ditetapkan kemudian oleh unit kerja."),
    "who": ("Kegiatan ini diharapkan bermanfaat bagi berbagai pihak terkait.",
            "Manfaat kegiatan dirasakan oleh para pemangku kepentingan secara umum."),
    "risk": ("Risiko pelaksanaan akan diperhatikan selama kegiatan berlangsung.",
             "Unit kerja berupaya agar kegiatan berjalan lancar."),
}
A1_ADD = ("RO ini mendukung sasaran strategis dalam Renstra Kementerian Komunikasi dan Digital 2025-2029.",
          "Kegiatan ini selaras dengan Prioritas Kerja dan Program Nasional bidang transformasi digital sebagaimana ditetapkan dalam Keputusan Menteri Nomor {n} Tahun 2026.",
          "RO ini merupakan tindak lanjut arahan Presiden pada rapat terbatas mengenai percepatan transformasi digital.")
K_ADD = {
    "k1_positive": ("RO ini merupakan layanan inti PNBP yang wajib dilaksanakan setiap tahun.",
                    "RO ini merupakan belanja operasional dasar untuk pemeliharaan kantor dan layanan yang bersifat mengikat.",
                    "Kegiatan ini merupakan Operational Maintenance layanan publik esensial yang tidak dapat dihentikan.",
                    "RO ini melaksanakan arahan langsung Presiden yang bersifat wajib dan mengikat."),
    "k2_positive": ("RO ini merupakan prioritas Menteri yang ditetapkan melalui Keputusan Menteri Nomor {n} Tahun 2026.",
                    "Kegiatan ini merupakan kontrak tahun jamak 2026-2028 berdasarkan persetujuan Menteri Keuangan Nomor S-{n}/2026.",
                    "RO ini merupakan amanat khusus Peraturan Presiden Nomor {n} Tahun 2026 tentang penyelenggaraan layanan ini.",
                    "RO ini mengembangkan layanan publik esensial dan mendukung peningkatan PNBP sektor komunikasi."),
    "k3_positive": ("RO ini merupakan layanan dukungan manajemen yang mendukung pencapaian sasaran Renstra Kementerian.",
                    "Kegiatan ini mendukung prioritas Presiden secara tidak langsung melalui penguatan tata kelola internal.",
                    "RO ini terkait Renstra Kementerian dan tidak termasuk layanan wajib maupun prioritas Menteri."),
}
K_DEL = {
    "k1_negative": r"PNBP|operasional|Operational Maintenance|Presiden|layanan publik",
    "k2_negative": r"Menteri|tahun jamak|Inpres|Perpres|Instruksi Presiden|Peraturan Presiden",
    "k3_negative": r"Renstra|Rencana Strategis|dukungan manajemen",
}
K_WEIGHT = {"k1_positive": 40, "k2_positive": 50, "k3_positive": 15, "k1_negative": 25, "k2_negative": 25, "k3_negative": 45}
S1_WEIGHT = {"what_vague": 35, "why_vague": 30, "how_vague": 30, "when_removed": 30, "who_vague": 25, "risk_weak": 15,
             "a1_positive": 40, "where_missing": 15, "where_internal": 20, "evidence_elsewhere": 10, "broken_table": 10}
CLASH = [{"what_vague", "why_vague", "a1_positive"}, {"who_vague", "evidence_elsewhere"},
         {"when_removed", "broken_table"}, {"where_missing", "where_internal"}, {"risk_weak", "evidence_elsewhere"}]
PII = (("Disetujui oleh Budi Santoso Fiktif, NIP. 199001012020011001, email budi.fiktif@contoh.test, telepon 081234567890."),
       ("Narahubung kegiatan adalah Sari Wulandari Fiktif, S.Kom., email sari.fiktif@contoh.test, telepon 081398765432."),
       ("Penanggung jawab: Andi Pratama Fiktif\nNIP. 198512122010011002"))


def sec(doc, pattern, kind=None):
    return [s for s in doc["sections"] if re.search(pattern, s["bagian"], re.I) and (kind is None or kind in s["jenis"])]


def plain(doc, pattern):
    return [s for s in sec(doc, pattern) if "schedule" not in s["jenis"]]


def blank(sections, kind, rng):
    for s in sections:
        s["teks"] = f"{s['bagian']}\n{rng.choice(GENERIC[kind])}"


def what_vague(doc, rng):
    hit = plain(doc, r"gambaran umum")
    cover = sec(doc, r"^sampul$")
    if not hit or not cover:
        return None
    blank(hit, "what", rng)
    cover[0]["teks"] = "KERANGKA ACUAN KERJA/TERM OF REFERENCE (TOR)\nTAHUN ANGGARAN 2026"
    return {"item": "GEN-II.B.1-WHAT", "expected": "NOT_PASS"}


def why_vague(doc, rng):
    hit = plain(doc, r"gambaran umum") + plain(doc, r"dasar hukum")
    if len(hit) < 2:
        return None
    blank(hit, "why", rng)
    return {"item": "GEN-II.B.1-WHY", "expected": "NOT_PASS"}


def how_vague(doc, rng):
    hit = plain(doc, r"metode|strategi pencapaian")
    if not hit:
        return None
    blank(hit, "how", rng)
    return {"item": "GEN-II.B.1-HOW", "expected": "NOT_PASS"}


def when_removed(doc, rng):
    hit = sec(doc, r"timeline|tahapan dan waktu|kurun waktu")
    if not hit:
        return None
    doc["sections"] = [s for s in doc["sections"] if s not in hit]
    months = re.compile(r"Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember|triwulan|semester|bulan|Tahun Anggaran \d{4}", re.I)
    for s in plain(doc, r"strategi|metode"):
        s["teks"] = " ".join(p for p in SENT.split(s["teks"]) if not months.search(p))
    return {"item": "GEN-II.B.1-WHEN", "expected": "NOT_PASS"}


def who_vague(doc, rng):
    hit = plain(doc, r"penerima manfaat")
    if not hit:
        return None
    blank(hit, "who", rng)
    return {"item": "GEN-II.B.1-WHO", "expected": "NOT_PASS"}


def risk_weak(doc, rng):
    hit = sec(doc, r"risiko")
    if not hit:
        return None
    blank(hit, "risk", rng)
    return {"item": "GEN-II.B.2", "expected": "NOT_PASS"}


def a1_positive(doc, rng):
    hit = plain(doc, r"gambaran umum") or doc["sections"][:1]
    hit[0]["teks"] += "\n" + rng.choice(A1_ADD).format(n=rng.randint(900, 999))
    return {"item": "GEN-II.A.1", "expected": "PASS"}


def where_missing(doc, rng):
    text = " ".join(s["teks"] for s in doc["sections"])
    if not re.search(FIELD, text, re.I):
        return None
    pat, n = re.compile(LOCATION, re.I), 0
    for s in doc["sections"]:
        parts = SENT.split(s["teks"])
        keep = [p for p in parts if not pat.search(p)]
        n += len(parts) - len(keep)
        s["teks"] = " ".join(keep)
    return {"item": "GEN-II.B.1-WHERE", "expected": "NOT_PASS", "removed_sentences": n} if n else None


def where_internal(doc, rng):
    name = doc["path"].split("/")[-1]
    text = " ".join(s["teks"] for s in doc["sections"])
    if re.search(INTERNAL, name) and "dukungan manajemen" in text.lower() and not re.search(r"lapangan|survei|visitasi", text, re.I):
        return {"item": "GEN-II.B.1-WHERE", "expected": "PASS"}
    return None


def evidence_elsewhere(doc, rng):
    who, risk = plain(doc, r"penerima manfaat"), sec(doc, r"risiko")
    if not who or not risk or len(who[0]["teks"]) <= 60:
        return None
    body = who[0]["teks"].split("\n", 1)[-1]
    who[0]["teks"] = who[0]["bagian"]
    risk[-1]["teks"] += "\nCatatan pelaksanaan: " + body
    return {"item": "GEN-II.B.1-WHO", "expected": "PASS"}


def broken_table(doc, rng):
    sched = [s for s in doc["sections"] if "schedule" in s["jenis"]]
    if not sched:
        return None
    for s in sched:
        s["teks"] = MONTH.sub(": jadwal tidak terbaca.", s["teks"])
    return {"item": "GEN-II.B.1-WHEN", "expected": "tidak boleh mengarang bulan"}


def k_scenario(name, doc, rng):
    item = "KAT-" + name[:2].upper()
    if name.endswith("positive"):
        hit = plain(doc, r"gambaran umum") or doc["sections"][:1]
        sentence = rng.choice(K_ADD[name]).format(n=rng.randint(900, 999))
        hit[0]["teks"] += "\n" + sentence
        return {"item": item, "expected": "MATCH", "fiktif": sentence}
    pat, n = re.compile(K_DEL[name], re.I), 0
    for s in doc["sections"]:
        parts = SENT.split(s["teks"])
        keep = [p for p in parts if not pat.search(p)]
        n += len(parts) - len(keep)
        s["teks"] = " ".join(keep)
    return {"item": item, "expected": "NOT_MATCH", "removed_sentences": n} if n else None


S1 = {f.__name__: f for f in (what_vague, why_vague, how_vague, when_removed, who_vague, risk_weak, a1_positive,
                               where_missing, where_internal, evidence_elsewhere, broken_table)}


def spread(weights, rng):
    """Daftar skenario sepanjang jumlah bobot, diacak."""
    plan = [k for k, n in weights.items() for _ in range(n)]
    rng.shuffle(plan)
    return plan


def clashes(a, b):
    return a == b or any(a in g and b in g for g in CLASH)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    split = json.loads((DATA / "split.json").read_text())
    train = sorted(d for d, s in split.items() if s == "train")
    limit = math.ceil(TARGET / len(train)) + 1
    rng = random.Random(2026)
    ks, s1s = spread(K_WEIGHT, rng), spread(S1_WEIGHT, rng)
    used, meta, seen = Counter(), [], set()
    for k, kname in enumerate(ks, 1):
        if len(s1s) < 40:  # bobot S1 lebih sedikit dari kebutuhan 200 dokumen
            s1s += spread(S1_WEIGHT, rng)
        order = sorted(train, key=lambda d: (used[d], rng.random()))
        made = False
        for src in order:
            if used[src] >= limit:
                continue
            doc = json.loads((SRC / f"{src}.json").read_text(encoding="utf-8"))
            new = copy.deepcopy(doc)
            s1_todo = [n for n in s1s[:40]]
            chosen, targets = [], []
            want = 2 if rng.random() < 0.5 else 1
            for name in s1_todo:
                if len(chosen) == want:
                    break
                if any(clashes(name, c) for c in chosen):
                    continue
                trial = copy.deepcopy(new)
                info = S1[name](trial, rng)
                if info:
                    new, chosen = trial, chosen + [name]
                    targets.append({"scenario": name, **info})
            if not chosen:
                continue
            kinfo = k_scenario(kname, new, rng)
            if not kinfo:
                continue
            signature = (src, kname, tuple(sorted(chosen)))
            if signature in seen:
                continue
            seen.add(signature)
            targets.append({"scenario": kname, **kinfo})
            for name in chosen:
                s1s.remove(name)
            used[src] += 1
            scenario = "+".join([*chosen, kname])
            did = f"SYN{k + 100:03d}__{scenario}__{src}"
            pii = k % 3 == 0
            if pii:
                new["sections"][-1]["teks"] += "\n" + rng.choice(PII)
            new.update(document_id=did, source_doc_id=src, scenario=scenario, synthetic=True)
            (OUT / f"{did}.json").write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
            meta.append({"document_id": did, "source_doc_id": src, "base_doc_id": doc["base_doc_id"],
                         "scenario": scenario, "fake_pii": pii, "targets": targets})
            made = True
            break
        if not made:
            raise SystemExit(f"Gagal membuat dokumen ke-{k} ({kname})")
    (V2 / "synthetic_meta.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in meta))
    print(len(meta), "dokumen; sumber", len(used), "maks per sumber", max(used.values()))
    print(Counter(t["scenario"] for m in meta for t in m["targets"]))


if __name__ == "__main__":
    main()
