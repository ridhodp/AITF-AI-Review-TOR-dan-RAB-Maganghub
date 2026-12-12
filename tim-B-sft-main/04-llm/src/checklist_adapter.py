"""Adapter: output tim retrieval -> input LLM tim kita (v2, 2026-11-21, format retrieval 20-11).

Input  : folder hasil retrieval, satu subfolder per TOR berisi run `screening1_<YYYYMMDD-HHMM>/` (checklist_II.A.1/II.B.1/II.B.2)
         dan `screening2_<...>/` (checklist_K1..K3). Run terbaru per TOR dan screening yang dipakai.
         Per query: {query_id, query, section{judul}, chunk_tor[{id, ukuran, text, top_k[acuan]}]}; acuan membawa dokumen, bagian, halaman, pasal, skor.
Keluar : satu TOR = {tor, tor_nama, items{item: query}, catatan[]}. Query sama dengan yang dipakai ablation_core.plan():
         {item, query_id, query, status, fallback, sections[], chunk_tor[{id, bagian, jenis, ukuran, text}], acuan[{dokumen, bagian, halaman, pasal, skor, text}]}
Aturan :
- Query unsur yang tidak dikirim retrieval diisi dari unsur saudara (WHAT/WHY <-> II.A.1 Gambaran Umum, WHERE <-> HOW); bila tetap kosong,
  status TIDAK_DITEMUKAN dan chunk_tor [] (LLM menilai tanpa bukti TOR -> NOT_PASS dengan rekomendasi).
- S2: query K1-* digabung ke KAT-K1 (chunk dan acuan unik). K4 tidak dikirim retrieval: dibuat dari gabungan chunk K1-K3, acuan = definisi Kepmen K4.
- Acuan dipilih unik per id, urut skor, bergiliran antardokumen, sampai batas token (II.A.1 1.200, S2 1.000). Halaman ditulis "213" atau "212-213".
- Token diperkirakan karakter/4 (tokenizer tidak diperlukan di adapter).
"""
import glob, json, os, re
from collections import defaultdict

UNSUR = ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW")
S1_ITEMS = ["GEN-II.A.1", *[f"GEN-II.B.1-{w}" for w in UNSUR], "GEN-II.B.2"]
S2_ITEMS = ["KAT-K1", "KAT-K2", "KAT-K3", "KAT-K4"]
QID = {"II.A.1-klasifikasi": "GEN-II.A.1", "II.B.2-RISIKO": "GEN-II.B.2", **{f"II.B.1-{w}": f"GEN-II.B.1-{w}" for w in UNSUR}}
SAUDARA = {"GEN-II.B.1-WHAT": ["GEN-II.B.1-WHY", "GEN-II.A.1"], "GEN-II.B.1-WHY": ["GEN-II.B.1-WHAT", "GEN-II.A.1"],
           "GEN-II.B.1-WHERE": ["GEN-II.B.1-HOW"], "GEN-II.B.1-HOW": ["GEN-II.B.1-WHERE"], "GEN-II.A.1": ["GEN-II.B.1-WHAT", "GEN-II.B.1-WHY"]}
ACUAN_TOK = {"GEN-II.A.1": 1200, "KAT": 1000}
KEPMEN_K4 = ("Kategori 4 (K4): RO Non-Strategis. Kategori ini merupakan RO yang tidak memenuhi kriteria Kategori 1, Kategori 2, maupun Kategori 3, "
             "serta tidak memiliki keterkaitan dengan tugas dan fungsi Satker pengusul, maupun pencapaian sasaran strategis kementerian.")
ROW = re.compile(r"^[^:;\n]{1,60}: [^\n]*;|: (?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)", re.M)
KODE = re.compile(r"\d{3}\.[A-Z]{2}\.\d{4}\.[A-Z]{3}\.\w{3}|\d{4}[.\-][A-Z]{3}[.\-]\w{3}|[A-Z]{3}[.\-]\d{3}")
tok = lambda s: len(s) // 4


def latest_runs(root):
    """{tor: [file]} memakai run terbaru per TOR untuk tiap screening; folder *-trash dilewati."""
    best = {}
    for f in glob.glob(os.path.join(root, "**", "*.json"), recursive=True):
        m = re.search(r"(screening[12])_(\d{8}-\d{4})", f)
        if "trash" in f or not m:
            continue
        tor = json.load(open(f, encoding="utf-8"))["tor"]
        key = (tor, m.group(1))
        if key not in best or m.group(2) > best[key][0]:
            best[key] = (m.group(2), os.path.dirname(f))
    out = defaultdict(list)
    for (tor, _), (_, d) in best.items():
        out[tor] += sorted(glob.glob(os.path.join(d, "*.json")))
    return dict(out)


def halaman(h):
    if isinstance(h, list):
        return f"{min(h)}-{max(h)}" if len(set(h)) > 1 else str(h[0])
    return "" if h is None else str(h)


def pilih_acuan(hits, budget):
    """Unik per id, urut skor, bergiliran antardokumen sampai batas token."""
    uniq = {}
    for h in hits:
        if h["id"] not in uniq or h["skor"] > uniq[h["id"]]["skor"]:
            uniq[h["id"]] = h
    per_dok = defaultdict(list)
    for h in sorted(uniq.values(), key=lambda h: -h["skor"]):
        per_dok[h["dokumen"]].append(h)
    order, i = [], 0
    while any(len(v) > i for v in per_dok.values()):
        order += [v[i] for v in sorted(per_dok.values(), key=lambda v: -v[0]["skor"]) if len(v) > i]
        i += 1
    out, n = [], 0
    for h in order:
        if out and n + tok(h["text"]) > budget:
            continue
        out.append({"dokumen": h["dokumen"], "bagian": h.get("bagian") or "", "halaman": halaman(h.get("halaman")),
                    "pasal": h.get("pasal"), "skor": h["skor"], "text": h["text"]})
        n += tok(h["text"])
    return out


def _query(item, qs, budget):
    chunks, seen, hits = [], set(), []
    for q in qs:
        for c in q["chunk_tor"]:
            if c["text"] not in seen:
                seen.add(c["text"])
                chunks.append({"id": f"{q['query_id']}#{c['id']}", "bagian": q["section"]["judul"],
                               "jenis": "tabel" if ROW.search(c["text"]) else "teks", "ukuran": tok(c["text"]), "text": c["text"]})
            hits += c.get("top_k") or []
    return {"item": item, "query_id": ",".join(q["query_id"] for q in qs), "query": " | ".join(q["query"] for q in qs),
            "status": "OK", "fallback": False, "sections": list(dict.fromkeys(c["bagian"] for c in chunks)),
            "chunk_tor": chunks, "acuan": pilih_acuan(hits, budget) if hits else []}


def load_retrieval(files):
    """File satu TOR (run terbaru) -> input LLM per pertanyaan."""
    docs = [json.load(open(f, encoding="utf-8")) for f in files]
    nama = docs[0]["tor"]
    raw, catatan = defaultdict(list), []
    for d in docs:
        if not d["hasil_per_chunk_tor"]:
            catatan.append(f"{d['checklist']['id']}: file tanpa hasil")
        for q in d["hasil_per_chunk_tor"]:
            m = re.match(r"K(\d)-", q["query_id"])
            raw[f"KAT-K{m.group(1)}" if m else QID.get(q["query_id"], q["query_id"])].append(q)
    items = {it: _query(it, qs, ACUAN_TOK["KAT"] if it.startswith("KAT") else ACUAN_TOK.get(it, 0)) for it, qs in raw.items()}
    for it in S1_ITEMS:
        if it in items and items[it]["chunk_tor"]:
            continue
        src = next((s for s in SAUDARA.get(it, []) if s in items and items[s]["chunk_tor"] and items[s]["status"] == "OK"), None)
        base = {"item": it, "query_id": "", "query": "", "acuan": [], "sections": [], "chunk_tor": []}
        if src:
            items[it] = {**items[src], **{k: base[k] for k in ("item", "query_id", "query")}, "status": f"DARI_{src}", "fallback": True,
                         "acuan": items[src]["acuan"] if it == "GEN-II.A.1" else []}
        else:
            items[it] = {**base, "status": "TIDAK_DITEMUKAN", "fallback": True}
        catatan.append(f"{it}: {items[it]['status']}")
    if any(k in items for k in S2_ITEMS[:3]):
        allc = list({c["text"]: c for k in S2_ITEMS[:3] if k in items for c in items[k]["chunk_tor"]}.values())
        items["KAT-K4"] = {"item": "KAT-K4", "query_id": "", "query": "gabungan K1-K3", "status": "DARI_K1_K3", "fallback": True,
                           "sections": list(dict.fromkeys(c["bagian"] for c in allc)), "chunk_tor": allc,
                           "acuan": [{"dokumen": "Draft Kepmen v3 kategorisasi RO", "bagian": "Kategori 4", "halaman": "", "pasal": None, "skor": None, "text": KEPMEN_K4}]}
    m = KODE.search(nama)
    return {"tor": m.group(0) if m else nama, "tor_nama": nama, "items": items, "catatan": catatan}


def to_output(tor, checklist, answers):
    """Jawaban LLM v8.x per item -> keluaran per checklist, sejajar dengan file retrieval.
    answers: {item: {bukti, reasoning, status, recommendation}}. II.B.1 PASS hanya bila 6/6 unsur PASS."""
    if checklist == "II.B.1":
        unsur = {i.rsplit("-", 1)[1]: a for i, a in answers.items() if i.startswith("GEN-II.B.1-")}
        status = "PASS" if len(unsur) == 6 and all(a.get("status") == "PASS" for a in unsur.values()) else "NOT_PASS"
        return {"tor": tor, "checklist": {"id": checklist}, "hasil": {"status": status, "unsur": unsur}}
    return {"tor": tor, "checklist": {"id": checklist}, "hasil": answers[f"GEN-{checklist}"]}
