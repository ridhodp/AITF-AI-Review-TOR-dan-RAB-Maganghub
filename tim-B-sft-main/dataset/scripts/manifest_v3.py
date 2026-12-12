#!/usr/bin/env python3
"""Manifest 300 TOR sintetis baru (v3) untuk ditulis subagent: 20 batch x 15 dokumen. Sumber gaya hanya dari train."""
from __future__ import annotations

import json
import random
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
V3 = DATA / "v3"
DOCS, BATCHES = 300, 20
TOPICS = ("literasi digital UMKM", "pemantauan spektrum frekuensi", "penyusunan regulasi pelindungan data", "pusat data nasional",
          "beasiswa talenta digital", "layanan BMN", "layanan kearsipan", "perencanaan dan penganggaran", "manajemen SDM internal",
          "pengawasan konten negatif", "pengelolaan PNBP sertifikasi perangkat", "jaringan internet desa 3T", "keterbukaan informasi publik",
          "pelatihan aparatur AI", "survei indeks transformasi digital", "pemeliharaan aplikasi layanan publik", "kerja sama internasional",
          "pengawasan pos dan logistik", "keamanan siber instansi", "diseminasi informasi kebijakan", "layanan hukum internal",
          "monitoring dan evaluasi kinerja", "riset kebijakan digital", "akreditasi lembaga penyiaran", "pengadaan sarana kampus STMM")


def state(rng, present):
    return "ada" if rng.random() < present else rng.choice(("samar", "tidak_ada"))


def main():
    V3.mkdir(exist_ok=True)
    split = json.loads((DATA / "split.json").read_text())
    train = sorted(d for d, s in split.items() if s == "train")
    rng = random.Random(3003)
    rng.shuffle(train)
    rows = []
    for k in range(DOCS):
        where = rng.choices(("lokasi_disebut", "internal_tanpa_lokasi", "lapangan_tanpa_lokasi"), (45, 30, 25))[0]
        rows.append({"document_id": f"GEN{k + 1:03d}", "batch": k % BATCHES + 1, "style_source": train[k % len(train)],
                     "topic": TOPICS[k % len(TOPICS)], "year": rng.choice((2026, 2027)),
                     "what": state(rng, .7), "why": state(rng, .7), "who": state(rng, .7), "when": state(rng, .7),
                     "how": state(rng, .7), "risk": state(rng, .65), "where": where,
                     "a1_keterkaitan": rng.random() < .5,
                     "kategori": rng.choices(("K1", "K2", "K3", "tanpa_kategori"), (25, 30, 20, 25))[0],
                     "jadwal": rng.choice(("kalimat", "tabel_bulan", "tidak_terbaca")), "fake_pii": k % 3 == 0})
    (V3 / "manifest.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(len(rows), "dokumen,", BATCHES, "batch")


if __name__ == "__main__":
    main()
