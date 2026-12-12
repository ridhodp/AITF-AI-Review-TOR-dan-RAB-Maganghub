"""Adaptor: output retrieval Screening 1 / 2 -> request LLM (format yang dibaca reasoning_screening.py, prompt v8.4).

Dari kode, langsung atas hasil di memori:

    request = request_dari_tor(rows, name)                      # jalankan kedua screening lalu susun request
    request = build_request(load_registry(), s1=s1, s2=s2)      # bila hasil screening sudah ada

Dari file JSON hasil screening (jalankan dari backend/):

    python -m app.services.retrieval.adaptor_llm --s1 s1.json --s2 s2.json --out request.json

pertanyaan, syarat_lolos, dan kategori diambil dari registry_screening.json.
"""
import argparse
import json
import re
from pathlib import Path

from app.services.retrieval.rujukan_tor import RUJUKAN_SLOT, item_rujukan

REGISTRY = Path(__file__).with_name("registry_screening.json")
ACUAN_TOP, ACUAN_CHARS = 5, 450          # TOTAL acuan II.A.1 ke LLM (narasi + rujukan) = top-5; teks dipangkas
ACUAN_MAX_PER_DOKUMEN = 3                # maks acuan per kunci ACUAN_BATAS_PER (0 = tanpa batas)
ACUAN_BATAS_PER = "dokumen"              # "dokumen" (judul; terbaik di ablasi) | "kategori" (Renstra induk + Lampiran = 1)
RUJUKAN_TOP = RUJUKAN_SLOT               # slot acuan jalur rujukan di acuan final (4 narasi + 1 rujukan)
                                         # Ada rujukan -> 4 narasi + 1 rujukan; tanpa rujukan -> 5 narasi (= dense murni)
ACUAN_URUT = "dense"                     # urutan antar chunk TOR: "dense" (cosine mentah, absolut) | "skor" (fusi, relatif per query)


def table_to_rows(lines):
    """Tabel markdown -> baris "Kolom: nilai; ..." (format yang dipakai saat model dilatih)."""
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in lines if not re.match(r"^\|[\s:\-|]+\|$", row.strip())]
    head, body = cells[0], cells[1:] or cells[:1]
    return "\n".join("; ".join(f"{h}: {v}" if h else v for h, v in zip(head, row) if v) for row in body)


def split_evidence(title, text):
    """Satu chunk TOR -> [{bagian, jenis, teks}]; tabel jadi evidence tersendiri."""
    if text.startswith(title + "\n"):
        text = text[len(title) + 1:]
    out, buf, kind = [], [], "teks"

    def flush():
        body = table_to_rows(buf) if kind == "tabel" else "\n".join(buf).strip()
        if body:
            out.append({"bagian": title, "jenis": kind, "teks": body})
        buf.clear()

    for line in text.split("\n"):
        if re.match(r"^\s*\[/?table\]\s*$", line, re.I):
            continue
        k = "tabel" if line.lstrip().startswith("|") else "teks"
        if k != kind:
            flush()
            kind = k
        buf.append(line)
    flush()
    return out


def tor_evidence(entries):
    """entries hasil_per_chunk_tor -> evidence TOR tanpa duplikat."""
    seen, out = set(), []
    for h in entries:
        for c in h["chunk_tor"]:
            for e in split_evidence(h["section"]["judul"], c["text"]):
                if e["teks"] not in seen:
                    seen.add(e["teks"])
                    out.append(e)
    return out


def pilih_acuan(entries, top=None, cap=None, batas_per=None, urut=None):
    """Gabungkan top_k semua chunk TOR -> acuan final: urut skor dense mentah (cosine; bisa dibandingkan antar chunk,
    beda dengan skor fusi hybrid yang relatif per query) atau skor fusi bila urut="skor"; dibatasi `cap` per
    kategori/dokumen; dipotong `top`."""
    top = ACUAN_TOP if top is None else top
    cap = ACUAN_MAX_PER_DOKUMEN if cap is None else cap
    batas_per = batas_per or ACUAN_BATAS_PER
    urut = urut or ACUAN_URUT

    def nilai(x):
        return x.get("skor_dense") if urut == "dense" and x.get("skor_dense") is not None else x["skor"]

    best = {}
    for h in entries:
        for c in h["chunk_tor"]:
            for k in c.get("top_k", []):
                if _slot_rujukan(k):  # slot rujukan diatur acuan_of, bukan diurut ulang dengan narasi
                    continue
                if k["id"] not in best or nilai(k) > nilai(best[k["id"]]):
                    best[k["id"]] = k

    def kunci(k):
        return (k.get("kategori") or k["dokumen"]) if batas_per == "kategori" else k["dokumen"]

    out, per = [], {}
    for k in sorted(best.values(), key=lambda k: -nilai(k)):  # gabungan antar chunk TOR bisa mengulang dokumen
        if cap <= 0 or per.get(kunci(k), 0) < cap:
            per[kunci(k)] = per.get(kunci(k), 0) + 1
            out.append(k)
    return out[:top]


def _acuan_ringkas(k):
    return {"dokumen": k["dokumen"], "bagian": k["bagian"][:150], "teks": k["text"][:ACUAN_CHARS],
            "halaman": "-".join(map(str, k["halaman"])) if isinstance(k["halaman"], list) else str(k["halaman"] or "")}


def _slot_rujukan(k):
    """Item top_k dari jalur rujukan; aturannya di rujukan_tor.item_rujukan (sama dengan references)."""
    return item_rujukan(k)


def acuan_of(entries):
    """Acuan final = narasi (pilih_acuan, urut cosine) + slot rujukan yang sudah disusun engine di top_k.
    Format sama dengan data training (dokumen, bagian, halaman, teks). Tanpa rujukan -> ACUAN_TOP narasi."""
    ruj, seen = [], set()
    for h in entries:
        for c in h["chunk_tor"]:
            for k in c.get("top_k", []):
                if _slot_rujukan(k) and k["id"] not in seen and len(ruj) < RUJUKAN_TOP:
                    seen.add(k["id"])
                    ruj.append(k)
    narasi = [k for k in pilih_acuan(entries) if k["id"] not in seen]
    return [_acuan_ringkas(k) for k in narasi[:ACUAN_TOP - len(ruj)] + ruj]


def load_registry(path=REGISTRY):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _pastikan_berhasil(hasil):
    """Butir/kategori yang gagal tidak boleh diteruskan sebagai bukti kosong: model akan menilainya tidak lolos."""
    gagal = [f"{cid}: {h['error']}" for cid, h in hasil.items() if h and h.get("error")]
    if gagal:
        raise ValueError("retrieval gagal -> " + "; ".join(gagal))


def build_request(registry, s1=None, s2=None):
    """s1 / s2 = isi JSON hasil retrieval (dict). -> request; bagian yang tidak diberikan tidak ditulis."""
    names = ([s2["tor"]] if s2 else []) + [v["tor"] for v in (s1 or {}).values()]
    if not names:
        raise ValueError("beri hasil Screening 1 dan/atau Screening 2")
    if len(set(names)) > 1:
        raise ValueError(f"file berasal dari TOR berbeda: {sorted(set(names))}")
    _pastikan_berhasil(s1 or {})
    _pastikan_berhasil(s2["screening2"]["dicek"] if s2 else {})
    req = {"tor": {"kode": names[0], "nama": names[0]}, "registry_versi": registry["registry_versi"]}
    if s1:
        req["induk"], req["screening_1"] = registry["induk"], []
        for ck in registry["screening_1"]:
            kode, induk = ck["kode"], ck.get("induk", ck["kode"])
            entries = [h for h in s1.get(induk, {}).get("hasil_per_chunk_tor", []) if induk == kode or h["query_id"] == kode]
            item = {k: v for k, v in ck.items() if k != "sumber"}
            req["screening_1"].append({**item, "evidence": tor_evidence(entries), "acuan": acuan_of(entries)})
    if s2:
        dicek = {cid: r or {} for cid, r in s2["screening2"]["dicek"].items()}
        entries = [h for r in dicek.values() for h in r.get("hasil_per_chunk_tor", [])]
        evidence = tor_evidence(entries)
        req["screening_2"] = {"kode": "S2", **registry["screening_2"], "evidence": evidence}
    return req


def request_dari_tor(rows, name, s1=None, s2=None):
    """Baris section TOR -> request LLM. s1 / s2 = Screener yang sudah dibuat (opsional, agar bisa dipakai ulang)."""
    from app.services.retrieval.retrieval_screening1 import screening1   # impor di sini: adaptor file tidak butuh model
    from app.services.retrieval.retrieval_screening2 import run_semua_kategori, screening2

    s1, s2 = s1 or screening1(), s2 or screening2()
    return build_request(load_registry(), s1=s1.run(s1.prepare(rows, name)), s2=run_semua_kategori(s2, s2.prepare(rows, name)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--s1", type=Path)
    ap.add_argument("--s2", type=Path)
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    def load(f):
        return json.loads(f.read_text(encoding="utf-8")) if f else None

    req = build_request(load_registry(args.registry), load(args.s1), load(args.s2))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(req, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"request ditulis ke {args.out} ({len(req.get('screening_1', []))} checklist S1, S2: {'ya' if 'screening_2' in req else 'tidak'})")


if __name__ == "__main__":
    main()
