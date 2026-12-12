"""Varian prompt S2 untuk ablation (2026-11-21). Memakai prompt, verifier, dan jendela dari ablation_core.

P1 per_k      : 4 call per jendela (K1..K4), prompt penilai S2 v8.1, kategori = MATCH pertama (K4 AND antar jendela)
P2 satu_ciri  : 1 call per jendela, ciri K1-K3 {ada, bukti}, kategori diputuskan kode (v8.3 usulan A)
P3 ciri_contoh: P2 + contoh singkat ciri dan bukan-ciri
P4 langsung   : 1 call per jendela, model langsung memberi kategori + bukti (tanpa ciri per K)
P5 tanpa_acuan: P2 tanpa evidence REF (definisi kategori tetap di system prompt)
"""
import re
import ablation_core as C

KS = ("K1", "K2", "K3")
VARIAN = ("P1_per_k", "P2_satu_ciri", "P3_ciri_contoh", "P4_langsung", "P5_tanpa_acuan")
CONTOH = """
Contoh singkat:
- "pemeliharaan rutin server pusat data yang sudah beroperasi" -> ciri K1 (Operational Maintenance).
- "ditetapkan sebagai program prioritas melalui Keputusan Menteri Komunikasi dan Digital" -> ciri K2.
- "mendukung indikator Renstra Komdigi 2025-2029: persentase ..." -> ciri K3.
- "Dasar Hukum: Undang-Undang Nomor 17 Tahun 2003 tentang Keuangan Negara" -> bukan ciri kategori."""
SYSTEM_LANGSUNG = ("""Anda asisten kategorisasi Rincian Output (RO). Tentukan kategori RO hanya berdasarkan evidence.
Evidence REF adalah definisi kategori atau dokumen acuan. Evidence TOR adalah bukti tentang RO.
Ciri kategori:
""" + "\n".join(f"- {k}: {v}" for k, v in C.S2_CIRI.items()) + "\n" + C.BUKAN_CIRI + """
Jawab satu objek JSON berbahasa Indonesia tanpa teks lain dengan kunci bukti, reasoning, kategori.
""" + C.BUKTI + """
Bukti hanya dari evidence TOR. kategori: K1, K2, atau K3 bila cirinya terbukti (pilih yang pertama dalam urutan K1, K2, K3); K4 bila tidak ada ciri. K1-K3 wajib punya bukti TOR.
Bentuk jawaban: {"bukti":[...],"reasoning":"...","kategori":"..."}""")


def kepmen(doc, k):
    return {"dokumen": "Draft Kepmen v3 kategorisasi RO", "bagian": f"Kategori {k[-1]}", "halaman": "", "text": doc["kepmen"][f"KAT-{k}"]}


def query(doc, peta, acuan):
    return {"chunk_tor": [doc["chunks"][i] for i in doc["peta"][peta]], "acuan": acuan, "fallback": False, "query": "", "item": "S2"}


def rencana(doc, varian, B):
    """-> daftar unit {unit, tor, ref, win}. P1 punya 4 unit (KAT-K1..K4), varian lain 1 unit (S2)."""
    if varian == "P1_per_k":
        units = [(f"KAT-{k}", query(doc, k, doc["acuan"][k] + [kepmen(doc, k)]), B[k]) for k in KS]
        units.append(("KAT-K4", query(doc, "K3", [kepmen(doc, "K4")]), B["K3"]))
    else:
        ref = [] if varian == "P5_tanpa_acuan" else [a for k in KS for a in doc["acuan"][k]] + [kepmen(doc, f"K{i}") for i in range(1, 5)]
        units = [("S2", query(doc, "gabungan", ref), B["gabungan"])]
    out = []
    for unit, q, b in units:
        tor, ref = C.evidence_of(q)
        out.append({"unit": unit, "tor": tor, "ref": ref, "win": C.windows(tor, b) or [[]]})
    return out


def pesan(doc_id, varian, u, w, jendela):
    if varian == "P1_per_k":
        return C.msgs_penilai(doc_id, u["unit"], w, u["ref"], jendela)
    if varian == "P4_langsung":
        m = C.msgs_s2(doc_id, w, u["ref"], jendela)
        return [{"role": "system", "content": SYSTEM_LANGSUNG + C.TABLE_RULE + (C.ACUAN_RULE_S2 if u["ref"] else "")}, m[1]]
    m = C.msgs_s2(doc_id, w, u["ref"], jendela)
    if varian == "P3_ciri_contoh":
        m[0]["content"] += CONTOH
    return m


def cek(varian, unit, out, evidence):
    if varian == "P1_per_k":
        return C.verify(unit, out, evidence)
    if varian == "P4_langsung":
        if not isinstance(out, dict) or out.get("kategori") not in ("K1", "K2", "K3", "K4"):
            return ["PARSE_FAILED"]
        by_id = {e["evidence_id"]: e for e in evidence}
        bukti = out.get("bukti") if isinstance(out.get("bukti"), list) else []
        err = ["TANPA_BUKTI"] if out["kategori"] != "K4" and not bukti else []
        return sorted(set(err + [x for b in bukti for x in C.bukti_errors("KAT-K1", b, by_id)]))
    return C.verify_s2(out, evidence)


def putuskan(varian, hasil):
    """hasil: {unit: [(jawaban, kesalahan) per jendela]} -> (kategori, tanda)."""
    if varian == "P1_per_k":
        st = {u: C.gabung(u, h)[0] for u, h in hasil.items()}
        st = {u: (a or {}).get("status") for u, a in st.items()}
        return C.first_match(st) or "tidak ada", []
    h = hasil["S2"]
    if varian == "P4_langsung":
        ok = [a["kategori"] for a, e in h if isinstance(a, dict) and a.get("kategori") in ("K1", "K2", "K3") and not e]
        return (min(ok) if ok else "K4"), []
    _, kat, tanda = C.gabung_s2(h)
    return kat, tanda
