"""Kontrak output LLM bersama untuk backend/frontend (usulan 2026-11-17).

Setiap tim tetap melatih model dengan format jawabannya sendiri. Normalizer di sini mengubah jawaban kedua tim
ke satu bentuk per butir: {kode, nama, lolos, alasan, saran, bukti[{bagian, kutipan}], sub[]}.
"""
import re

# Kode tampilan. Tim kita memakai II.A.1, II.B.1 (5W+1H), II.B.2 (risiko), sama dengan tim retrieval.
KODE = {
    "II.A.1": ("II.A.1", "Keterkaitan dengan PN/RPJMN/RKP/PKPN/Renstra/Direktif"),
    "II.B.1": ("II.B.1", "Rincian Output dalam aspek 5W+1H"),
    "II.B.2": ("II.B.2", "Manajemen risiko program"),
    "I.M.1": ("I.M.1", "Latar Belakang"), "I.M.2": ("I.M.2", "Dasar Hukum"), "I.M.3": ("I.M.3", "Gambaran Umum"),
    "I.N.1": ("I.N.1", "Penerima Manfaat"),
    "I.O.1": ("I.O.1", "Strategi Pencapaian Keluaran"), "I.O.2": ("I.O.2", "Metode Pelaksanaan"), "I.O.3": ("I.O.3", "Tahapan dan Waktu Pelaksanaan"),
    "I.P": ("I.P.1", "Kurun Waktu Pencapaian Keluaran"), "I.Q": ("I.Q.1", "Biaya yang Diperlukan"), "I.R": ("I.R.1", "Manajemen Risiko"),
}
INDUK = {"I.M.1": ["I.M.2", "I.M.3"], "I.O.1": ["I.O.2", "I.O.3"]}
KATEGORI = {"K1": "RO Wajib", "K2": "RO Prioritas Strategis", "K3": "RO Strategis/Diskresioner", "K4": "RO Non-Strategis"}
UNSUR = ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW")


def butir(kode, lolos, alasan, saran, bukti, sub=None):
    resmi, nama = KODE.get(kode, (kode, kode))
    return {"kode": resmi, "nama": nama, "lolos": bool(lolos), "alasan": alasan or "", "saran": "" if lolos else (saran or ""),
            "bukti": bukti, "sub": sub or []}


def dari_v8(kode, ans, evidence=None):
    """Jawaban tim kita (v8.1: bukti, reasoning, status, recommendation) -> butir."""
    bukti = [{"sumber": "acuan" if str(b.get("evidence_id", "")).startswith("REF") else "TOR", "bagian": b.get("bagian", ""), "kutipan": b.get("isi", "")}
             for b in ans.get("bukti") or [] if isinstance(b, dict)]
    rec = ans.get("recommendation", "")
    return butir(kode, ans.get("status") in ("PASS", "MATCH"), ans.get("reasoning", ""), "" if rec == "-" else rec, bukti)


def dari_v8_5w1h(unsur):
    """{WHAT: jawaban v8.1, ...} -> butir II.B.1 dengan 6 sub; lolos hanya bila 6/6."""
    sub = [{**dari_v8("II.B.1", unsur[w]), "kode": f"II.B.1-{w}", "nama": w} for w in UNSUR if w in unsur]
    lolos = len(sub) == 6 and all(s["lolos"] for s in sub)
    gagal = [s["nama"] for s in sub if not s["lolos"]]
    alasan = "Keenam unsur 5W+1H terpenuhi." if lolos else f"Unsur belum terpenuhi: {', '.join(gagal)}."
    saran = " ".join(s["saran"] for s in sub if s["saran"])
    return butir("II.B.1", lolos, alasan, saran, [], sub)


def dari_v8_kategori(jawaban):
    """{K1: jawaban v8.1, ...} (berurutan, berhenti di MATCH pertama) -> butir S2.
    Bentuk sama dengan butir S1, ditambah `kategori`. Langkah K yang dijalankan masuk `sub`."""
    sub, kat = [], None
    for k in KATEGORI:
        if k not in jawaban:
            break
        s = {**dari_v8("KAT", jawaban[k]), "kode": f"KAT-{k}", "nama": f"{k} {KATEGORI[k]}"}
        sub.append(s)
        if s["lolos"]:
            kat = k
            break
    if kat:
        akhir = sub[-1]
        return {**butir("KAT", True, akhir["alasan"], "", akhir["bukti"], sub), "nama": "Kategori Rincian Output", "kategori": kat}
    # Semua NOT_MATCH: aturan belum disepakati (dok. 20 §8 no. 4), sementara kategori null dan diserahkan ke reviewer.
    return {**butir("KAT", False, "Tidak ada kategori K1-K4 yang cocok; perlu dicek reviewer.", "", [], sub),
            "nama": "Kategori Rincian Output", "kategori": None}


def dari_logis(out, bagian):
    """Jawaban tim lain ({kode: {logis, alasan, saran}}) -> daftar butir; kutipan '...' di alasan jadi bukti."""
    res = {}
    for kode, a in out.items():
        kutip = re.findall(r"'([^']{5,})'", a.get("alasan", ""))
        res[kode] = butir(kode, a.get("logis"), a.get("alasan"), a.get("saran"), [{"sumber": "TOR", "bagian": bagian, "kutipan": k} for k in kutip])
    for induk, anak in INDUK.items():
        if induk in res:
            res[induk]["sub"] = [res.pop(k) for k in anak if k in res]
    return list(res.values())


def dokumen(tor_id, butir_list, kategori=None):
    """Satu TOR untuk backend: screening 1 dipisah kelengkapan (I.*) dan kualitas (II.*), screening 2 kategori."""
    urut = lambda b: [int(x) if x.isdigit() else x for x in re.split(r"[.\-]", b["kode"])]
    s1 = sorted(butir_list, key=urut)
    return {"tor_id": tor_id,
            "screening_1": {"kelengkapan": [b for b in s1 if b["kode"].startswith("I.")],
                            "kualitas": [b for b in s1 if b["kode"].startswith("II.")],
                            "lolos": all(b["lolos"] for b in s1)},
            "screening_2": kategori}
