#!/usr/bin/env python3
"""Gerbang 3: recall masking pada data palsu yang disisipkan ke potongan TOR asli."""
from __future__ import annotations

import json
import random
from pathlib import Path

from pii_mask import DocMasker

DATA = Path(__file__).resolve().parents[1]
FIRST = ["Budi", "Siti", "Agus", "Dewi", "Rina", "Andi", "Fajar", "Lestari", "Hendra", "Wulan", "Yusuf", "Ratna",
         "Bambang", "Indah", "Rizky", "Nur", "Teguh", "Maya", "Dimas", "Ayu"]
LAST = ["Santoso", "Rahmawati", "Wibowo", "Kusuma", "Pratama", "Hidayat", "Saputra", "Lubis", "Siregar", "Nugroho",
        "Setiawan", "Hasibuan", "Purnomo", "Halim", "Gunawan"]
TEMPLATES = [
    "Menyetujui,\n{jab}\n{name}\nNIP. {nip}",
    "Penanggung Jawab: {name}, email {email}, telepon {phone}.",
    "Narahubung kegiatan adalah {name} ({phone}) yang dapat dihubungi melalui {email}.",
    "Disetujui oleh {name}, NIP {nip}.",
    "Nama: {name}\nJabatan: {jab}\nNIP: {nip}",
    "{name}, S.Kom., M.T. selaku Ketua Tim menyampaikan laporan.",
]
JAB = ["Kepala Biro Perencanaan", "Direktur Pengendalian", "Sekretaris Badan"]


def main():
    rng = random.Random(7)
    files = sorted((DATA / "extracted").glob("*.json"))
    rows, miss, fp = [], [], 0
    totals = {k: [0, 0] for k in ("PERSON", "NIP", "EMAIL", "PHONE")}
    for i in range(120):
        doc = json.loads(rng.choice(files).read_text(encoding="utf-8"))
        sec = rng.choice([s for s in doc["sections"] if len(s["teks"]) > 200])
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        fake = {"name": name, "jab": rng.choice(JAB),
                "nip": f"19{rng.randint(60, 99)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}20{rng.randint(10, 24)}{rng.randint(1, 12):02d}{rng.randint(1, 2)}{rng.randint(1, 999):03d}",
                "email": f"{name.split()[0].lower()}.{i}@contoh.test", "phone": f"08{rng.randint(11, 59)}{rng.randint(10000000, 99999999)}"}
        tpl = TEMPLATES[i % len(TEMPLATES)]
        snippet = tpl.format(**fake)
        text = sec["teks"][:600] + "\n" + snippet + "\n" + sec["teks"][600:1200]
        masked = DocMasker().mask(text)
        for kind, key in (("PERSON", "name"), ("NIP", "nip"), ("EMAIL", "email"), ("PHONE", "phone")):
            if "{" + key + "}" in tpl:
                totals[kind][0] += 1
                if fake[key] in masked:
                    miss.append({"jenis": kind, "nilai": fake[key], "template": tpl.split("{")[0][:30]})
                else:
                    totals[kind][1] += 1
        fp += masked.count("[PERSON_") - (0 if name in masked else 1)
    lines = ["# Laporan Presidio (Gerbang 3)", "",
             "120 potongan TOR asli (masked) disisipi data palsu dari 6 template. Model: spaCy `xx_ent_wiki_sm` + recognizer NIP, telepon, email, dan nama berkonteks.",
             "", "| Entitas | Disisipkan | Termasking | Recall |", "|---|---|---|---|"]
    for k, (n, ok) in totals.items():
        lines.append(f"| {k} | {n} | {ok} | {ok / n:.1%} |")
    lines += ["", f"Placeholder PERSON tambahan (kemungkinan false positive pada teks asli): {fp}", "", "## Kasus lolos", ""]
    lines += [f"- {m['jenis']}: `{m['nilai']}` (template: `{m['template']}`)" for m in miss] or ["- tidak ada"]
    (DATA / "presidio_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[4:10]), "\nlolos", len(miss), "fp", fp)


if __name__ == "__main__":
    main()
